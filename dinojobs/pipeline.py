"""Evaluate, dedupe and rank jobs from every source."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable

from .geo import is_us_location
from .experience import is_senior_title, required_years, student_or_phd_title
from .match import passes, score_text
from .models import FetchResult, Job
from .text import norm_key


def is_relevant_role(title, m):  # imported lazily: watch imports pipeline's siblings
    from .watch import is_relevant_role as f
    return f(title, m)

SOURCE_PRIORITY = ["greenhouse", "lever", "ashby", "workday", "oracle", "eightfold", "bamboohr", "recruitee",
                   "hn", "jsearch", "google_jobs", "jobspy"]
# Sources that read an employer's own job system, so their link is the company's posting.
COMPANY_SOURCES = ("greenhouse", "lever", "ashby", "workday", "oracle", "eightfold", "bamboohr", "recruitee")
UNKNOWN_YEARS = "experience not stated"

Fetcher = Callable[[], "list[Job] | FetchResult"]
Refiner = Callable[[list[Job]], "list[tuple[Job, str]]"]


@dataclass
class Options:
    mode: str = "strict"
    min_score: int = 10
    max_years: int = 3
    degree: str = "ms"
    allow_senior: bool = False
    allow_student_roles: bool = False  # keep intern / postdoc / PhD-only titles
    exclude_title: list[str] = field(default_factory=list)
    location: list[str] = field(default_factory=list)
    remote: bool = False
    days: int | None = None
    us_only: bool = True  # owner (2026-12-18): US jobs only; vague locations are kept


@dataclass
class SourceReport:
    name: str
    fetched: int = 0
    matched: int = 0
    kept: int = 0
    error: str | None = None
    skipped: str | None = None
    warnings: list[str] = field(default_factory=list)
    seconds: float = 0.0


@dataclass
class Dropped:
    job: Job
    reason: str


@dataclass
class Result:
    kept: list[Job]
    dropped: list[Dropped]
    reports: list[SourceReport]


def evaluate(job: Job, opts: Options, now: datetime | None = None) -> str | None:
    """Annotate the job and return a drop reason, or None if it is kept."""
    if not job.company_url and job.source in COMPANY_SOURCES:
        job.company_url = job.url  # a company board is the employer's own posting
    m = score_text(f"{job.title}\n{job.description}")
    job.score, job.tier, job.matched = m.score, m.tier, m.labels
    if opts.mode == "watch":
        if not is_relevant_role(job.title, m):
            return "keywords: not an ML / CV / AI role"
    elif not passes(opts.mode, m, opts.min_score):
        return f"keywords: not enough for --mode {opts.mode}"

    title_l = job.title.lower()
    for word in opts.exclude_title:
        if word and word.lower() in title_l:
            return f"title excluded: {word}"

    job.years = required_years(job.description, opts.degree)

    if not opts.allow_senior and is_senior_title(job.title):
        return "senior title"
    if not opts.allow_student_roles:
        why = student_or_phd_title(job.title, opts.degree)
        if why:
            return f"title: {why}"

    if job.years is None:
        if UNKNOWN_YEARS not in job.flags:
            job.flags.append(UNKNOWN_YEARS)
    elif job.years > opts.max_years:
        return f"requires {job.years} yrs (max {opts.max_years})"

    if opts.us_only and is_us_location(job.location) is False:
        return f"outside the US: {job.location}"
    loc_l = job.location.lower()
    if opts.remote and not (job.remote is True or "remote" in loc_l):
        return "not remote"
    if opts.location and job.location and job.remote is not True and "remote" not in loc_l:
        if not any(x.lower() in loc_l for x in opts.location if x):
            return f"location: {job.location}"

    if opts.days and job.posted:
        now = now or datetime.now(timezone.utc)
        if now - job.posted > timedelta(days=opts.days):
            return f"posted {job.posted.date().isoformat()} (older than {opts.days} days)"
    return None


def dedupe(jobs: list[Job]) -> list[Job]:
    """Merge exact normalized company + title matches, keeping the best source's copy."""
    def rank(j: Job):
        p = SOURCE_PRIORITY.index(j.source) if j.source in SOURCE_PRIORITY else len(SOURCE_PRIORITY)
        return (p, -len(j.description))

    groups: dict[str, list[Job]] = {}
    for j in jobs:
        groups.setdefault(f"{norm_key(j.company)}|{norm_key(j.title)}", []).append(j)
    out = []
    for group in groups.values():
        group.sort(key=rank)
        best = group[0]
        for other in group[1:]:
            if not best.company_url and other.company_url:
                best.company_url = other.company_url
            if other.source != best.source and other.source not in best.also_on:
                best.also_on.append(other.source)
            for s in other.also_on:
                if s != best.source and s not in best.also_on:
                    best.also_on.append(s)
        out.append(best)
    return out


def sort_key(job: Job, opts: Options):
    years = job.years if job.years is not None else opts.max_years + 0.5
    if opts.mode == "watch":  # new roles first, then by company tier
        return (not job.is_new, job.priority or 9, years, -job.score, job.company.lower())
    return (job.tier if job.tier is not None else 9, -job.score, years, job.company.lower())


def _run_one(name: str, fetcher: Fetcher) -> tuple[SourceReport, list[Job]]:
    report = SourceReport(name)
    t0 = time.monotonic()
    jobs: list[Job] = []
    try:
        got = fetcher()
        if isinstance(got, FetchResult):
            jobs, report.warnings = got.jobs, list(got.warnings)
        else:
            jobs = list(got)
    except Exception as exc:  # noqa: BLE001 - one broken source must never kill a search
        report.error = str(exc) or type(exc).__name__
    report.seconds = time.monotonic() - t0
    report.fetched = len(jobs)
    return report, jobs


def run(fetchers: dict[str, Fetcher], opts: Options, refine: Refiner | None = None,
        max_workers: int = 4, now: datetime | None = None) -> Result:
    reports: list[SourceReport] = []
    all_jobs: list[Job] = []
    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(fetchers) or 1))) as pool:
        futures = [pool.submit(_run_one, name, f) for name, f in fetchers.items()]
        for fut in futures:
            report, jobs = fut.result()
            reports.append(report)
            all_jobs.extend((report.name, j) for j in jobs)

    kept: list[tuple[str, Job]] = []
    dropped: list[Dropped] = []
    by_name = {r.name: r for r in reports}
    for name, job in all_jobs:
        reason = evaluate(job, opts, now)
        if reason is None or not reason.startswith("keywords"):
            by_name[name].matched += 1  # passed the keyword step
        if reason is None:
            kept.append((name, job))
        elif job.score > 0:  # only show near misses, not every unrelated posting
            dropped.append(Dropped(job, reason))

    kept_jobs = dedupe([j for _, j in kept])
    if refine and kept_jobs:
        removed = refine(kept_jobs)
        removed_ids = {id(j) for j, _ in removed}
        dropped.extend(Dropped(j, r) for j, r in removed)
        kept_jobs = [j for j in kept_jobs if id(j) not in removed_ids]

    kept_ids = {id(j) for j in kept_jobs}
    for name, job in kept:
        if id(job) in kept_ids:
            by_name[name].kept += 1
    kept_jobs.sort(key=lambda j: sort_key(j, opts))
    dropped.sort(key=lambda d: sort_key(d.job, opts))
    return Result(kept_jobs, dropped, reports)
