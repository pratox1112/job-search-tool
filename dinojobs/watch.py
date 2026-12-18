"""Company watch: check a fixed list of employers for ML / CV / AI roles that fit.

Owner (2026-12-17): a second search, separate from the DINO search, over watchlist.txt. It shows
ML/CV/AI roles at those companies with the same filters as the DINO search (years, seniority,
intern/PhD titles, optional LLM fit check), and marks roles not seen in an earlier check as NEW.

watchlist.txt lines:  tier | company | board | careers page
  board is one of:
    workday:tenant/wdN/site        oracle:host/siteNumber        eightfold:host/domain
    greenhouse:slug  lever:slug  ashby:slug  bamboohr:slug  recruitee:slug
    search    (no readable job system: a JobSpy Indeed search filtered to the company name)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from functools import partial
from pathlib import Path

from .boards import Board
from .match import Match
from .models import FetchResult, Job
from .sources import ats, careers, jobspy_src

KINDS = ("workday", "oracle", "eightfold", "greenhouse", "lever", "ashby", "bamboohr", "recruitee", "search")
SEEN_FILE = Path(__file__).resolve().parent.parent / ".cache" / "watch_seen.json"

# A title that is an ML / CV / AI / imaging-science role.
ROLE_TITLE_RE = re.compile(
    r"machine[\s\-]learning|\bML\b|\bMLE\b|\bAI\b|\bA\.I\.|artificial[\s\-]intelligence|computer[\s\-]vision"
    r"|deep[\s\-]learning|data[\s\-]scien|image[\s\-](?:analysis|processing|science)"
    r"|\bimaging[\s\-](?:scientist|engineer|AI|data|research|physicist|informatics|analy)"
    r"|(?:scientist|engineer|AI)\b[^|]{0,25}\bimaging\b"
    r"|computational[\s\-](?:patholog|imaging|scien)|research[\s\-](?:scientist|engineer)|applied[\s\-]scientist"
    r"|perception|foundation[\s\-]model|neural|\bvision\b|\bGenAI\b|generative|\bLLM",
    re.I)
TECH_TITLE_RE = re.compile(r"engineer|scientist|developer|researcher|analyst", re.I)


def is_relevant_role(title: str, m: Match | None = None) -> bool:
    """ML/CV/AI title, or a technical title whose posting matches the DINO keyword list."""
    if ROLE_TITLE_RE.search(title or ""):
        return True
    return bool(m and m.tiers and m.score >= 10 and TECH_TITLE_RE.search(title or ""))


@dataclass(frozen=True)
class Company:
    tier: int
    name: str
    kind: str
    spec: str
    careers_url: str = ""


def parse_line(line: str) -> Company:
    parts = [p.strip() for p in line.split("|")]
    if len(parts) < 3:
        raise ValueError("expected 'tier | company | board | careers page'")
    tier_s, name, board = parts[:3]
    if not tier_s.isdigit():
        raise ValueError(f"tier must be a number, got {tier_s!r}")
    kind, _, spec = board.partition(":")
    kind = kind.strip().lower()
    if kind not in KINDS:
        raise ValueError(f"unknown board type {kind!r}; use one of {', '.join(KINDS)}")
    if kind != "search" and not spec.strip():
        raise ValueError(f"{kind} needs a value after the colon")
    return Company(int(tier_s), name, kind, spec.strip(), parts[3] if len(parts) > 3 else "")


def read_watchlist(path: str | Path) -> tuple[list[Company], list[str]]:
    companies, problems = [], []
    for n, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            companies.append(parse_line(line))
        except ValueError as exc:
            problems.append(f"{Path(path).name} line {n}: {exc}")
    return companies, problems


def _title_wanted(title: str) -> bool:
    """Before fetching full text from a big employer: keep plausible ML/CV/AI titles only."""
    return bool(ROLE_TITLE_RE.search(title or "") or TECH_TITLE_RE.search(title or ""))


def _name_matches(company: str, wanted: str) -> bool:
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()  # noqa: E731
    a, b = norm(company), norm(wanted)
    return bool(a and b) and (b in a or a in b)


def search_company(c: Company, where: str = "United States", days: int | None = None) -> FetchResult:
    """No readable job system: search Indeed for the company's ML/CV/AI roles, keep that company only."""
    query = f'"{c.name}" ("machine learning" OR "computer vision" OR "deep learning" OR AI OR imaging)'
    got = jobspy_src.fetch([query], where, sites=["indeed"], results_wanted=50, days=days, quote=False)
    jobs = [j for j in got.jobs if _name_matches(j.company, c.name)]
    return FetchResult(jobs, got.warnings)


def fetcher_for(c: Company, where: str = "United States", days: int | None = None, client_factory=None):
    """A zero-argument fetcher for pipeline.run(); every job is labelled with the company and its tier."""
    client = (client_factory or careers.Client)

    def run():
        if c.kind == "search":
            result = search_company(c, where, days)
        elif c.kind in ("greenhouse", "lever", "ashby"):
            result = FetchResult(ats.fetch_board(Board(c.kind, c.spec, c.name)))
        else:
            fn = {"workday": careers.fetch_workday, "oracle": careers.fetch_oracle,
                  "eightfold": careers.fetch_eightfold, "bamboohr": careers.fetch_bamboohr,
                  "recruitee": careers.fetch_recruitee}[c.kind]
            result = FetchResult(fn(c.spec, c.name, _title_wanted, client()))
        for j in result.jobs:
            j.priority = c.tier
            if c.kind != "search":
                j.company = c.name  # the watchlist name, e.g. "Roche / Genentech" for every Roche board
        return result
    return run


def build_fetchers(companies: list[Company], tiers: list[int] | None = None, where: str = "United States",
                   days: int | None = None) -> dict:
    return {c.name: fetcher_for(c, where, days) for c in companies if not tiers or c.tier in tiers}


def job_key(job: Job) -> str:
    return f"{job.company.lower()}|{job.title.lower()}|{job.url}"


def mark_new(jobs: list[Job], path: str | Path = SEEN_FILE, today: date | None = None) -> int:
    """Flag jobs not seen in an earlier check as NEW and remember them. Returns how many were new."""
    path = Path(path)
    today_s = (today or date.today()).isoformat()
    try:
        seen = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, json.JSONDecodeError):
        seen = {}
    first_run = not seen  # the first check sets the baseline: nothing is "new" yet
    new = 0
    for j in jobs:
        k = job_key(j)
        if k not in seen:
            seen[k] = today_s
            if not first_run:
                j.is_new = True
                new += 1
        j.first_seen = seen[k]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(seen, indent=0), encoding="utf-8")
    return new
