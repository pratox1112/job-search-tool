"""JobSpy wrapper: keyword search across job sites (LinkedIn, Indeed, ...). Optional: `python-jobspy`.

This is scraping. Checked live on 2026-12-16 (python-jobspy 1.5.0) with a 10-result query:
  indeed     - works, full descriptions
  linkedin   - often blocked by IP (HTTP 429); works when not rate-limited
  glassdoor  - returns jobs but no descriptions, so keyword matching can't confirm them
  google     - returned no data
  zip_recruiter - blocked (HTTP 307)
JobSpy logs site failures instead of raising, so each site runs on its own and its log errors are
captured and reported as warnings; nothing fails silently.
"""

from __future__ import annotations

import importlib.util
import inspect
import logging
import math
import threading
from contextlib import contextmanager
from datetime import date, datetime, timezone

from ..models import FetchResult, Job, parse_iso
from .. import links

DEFAULT_SITES = ("indeed", "linkedin")
_log_lock = threading.Lock()


def available() -> bool:
    return importlib.util.find_spec("jobspy") is not None


def _clean(value):
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if type(value).__name__ in ("NaTType", "NAType"):
        return None
    return value


def _to_datetime(value) -> datetime | None:
    value = _clean(value)
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    return parse_iso(str(value))


def rows_to_jobs(rows) -> list[Job]:
    jobs = []
    for r in rows:
        title = _clean(r.get("title"))
        if not title:
            continue
        remote = _clean(r.get("is_remote"))
        job = Job(
            source="jobspy",
            title=str(title).strip(),
            company=str(_clean(r.get("company")) or "").strip(),
            url=str(_clean(r.get("job_url")) or _clean(r.get("job_url_direct")) or ""),
            description=str(_clean(r.get("description")) or ""),
            location=str(_clean(r.get("location")) or "").strip(),
            remote=bool(remote) if remote is not None else None,
            posted=_to_datetime(r.get("date_posted")),
        )
        direct = links.unwrap(str(_clean(r.get("job_url_direct")) or ""))
        job.company_url = direct if links.is_company_link(direct) else ""
        site = _clean(r.get("site"))
        if site:
            job.flags.append(f"via {site}")
        if not job.description:
            job.flags.append("no description from site")
        jobs.append(job)
    return jobs


def _country(where: str) -> str:
    w = (where or "").strip().lower()
    if w in ("", "united states", "usa", "us", "u.s.", "united states of america"):
        return "USA"
    return w.split(",")[-1].strip() or "USA"


def query_for(term: str) -> str:
    """Quote multi-word terms so Indeed/LinkedIn match the phrase, not the words anywhere."""
    return f'"{term}"' if " " in term.strip() else term


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record):
        self.messages.append(record.getMessage())


@contextmanager
def _capture_jobspy_logs():
    """Collect JobSpy's logged errors (and keep them off the terminal) while it runs."""
    logger = logging.getLogger("jobspy")
    handler = _Capture()
    with _log_lock:
        old_propagate = logger.propagate
        logger.addHandler(handler)
        logger.propagate = False
        try:
            yield handler.messages
        finally:
            logger.removeHandler(handler)
            logger.propagate = old_propagate


def _explain(site: str, message: str) -> str:
    if "429" in message:
        return f"{site}: blocked, rate-limited by IP (HTTP 429). Try again later."
    if "307" in message or "403" in message:
        return f"{site}: blocked by the site ({message})"
    return f"{site}: {message}"


def fetch(terms: list[str], where: str, sites=DEFAULT_SITES, results_wanted: int = 50,
          days: int | None = None, quote: bool = True) -> FetchResult:
    from jobspy import scrape_jobs  # lazy: optional dependency

    params = inspect.signature(scrape_jobs).parameters
    desc_kw = "fetch_description" if "fetch_description" in params else "linkedin_fetch_description"
    jobs: list[Job] = []
    warnings: list[str] = []
    per_site: dict[str, int] = {}
    for site in sites:
        site_errors: list[str] = []
        per_site[site] = 0
        for term in terms:
            kwargs = dict(site_name=[site], search_term=query_for(term) if quote else term, location=where,
                          results_wanted=results_wanted, hours_old=days * 24 if days else None,
                          country_indeed=_country(where), verbose=0)
            kwargs[desc_kw] = True
            if site == "google":
                kwargs["google_search_term"] = f"{term} jobs near {where}"
            with _capture_jobspy_logs() as logged:
                try:
                    df = scrape_jobs(**kwargs)
                except Exception as exc:  # noqa: BLE001 - one site must not stop the others
                    logged.append(f"{type(exc).__name__}: {exc}")
                    df = None
            site_errors += logged
            if df is not None and len(df):
                got = rows_to_jobs(df.to_dict("records"))
                per_site[site] += len(got)
                jobs.extend(got)
            if any("429" in m for m in logged):
                break  # rate-limited: more requests just make it worse
        for msg in dict.fromkeys(site_errors):
            warnings.append(_explain(site, msg))
        if site == "glassdoor" and per_site[site]:
            warnings.append("glassdoor: jobs come without descriptions, so only titles can match keywords")
    if not jobs and warnings:
        raise RuntimeError("no jobs from any site; " + " | ".join(warnings))
    summary = ", ".join(f"{s} {n}" for s, n in per_site.items())
    return FetchResult(jobs, [f"jobs per site: {summary}"] + warnings)
