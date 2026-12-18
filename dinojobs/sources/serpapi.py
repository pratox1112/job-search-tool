"""SerpApi: Google search over ATS domains to discover boards, and Google for Jobs.

Every SerpApi request costs money, so page counts are small and tests never call it.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import http
from .. import links
from ..boards import Board, append_company, parse_board
from ..models import FetchResult, Job
from . import ats

SEARCH_URL = "https://serpapi.com/search.json"
ATS_SITES = ("(site:boards.greenhouse.io OR site:job-boards.greenhouse.io OR "
             "site:jobs.lever.co OR site:jobs.ashbyhq.com)")
_AGO = re.compile(r"(\d+)\+?\s*(minute|hour|day|week|month)s?\s+ago", re.I)


def _check_error(data) -> dict:
    if not isinstance(data, dict):
        raise http.HTTPError("unexpected SerpApi response")
    if data.get("error"):
        # "Google hasn't returned any results" is a valid empty answer, not a failure.
        if "hasn't returned any results" in str(data["error"]):
            return {}
        raise http.HTTPError(f"SerpApi error: {data['error']}")
    return data


# ---------- discover ----------

def parse_discover(data: dict) -> list[Board]:
    boards: dict[str, Board] = {}
    for r in data.get("organic_results") or []:
        try:
            b = parse_board(r.get("link") or "")
        except ValueError:
            continue
        boards.setdefault(b.key(), b)
    return list(boards.values())


def discover_boards(terms: list[str], api_key: str, max_pages: int = 2) -> list[Board]:
    found: dict[str, Board] = {}
    for term in terms:
        for page in range(max_pages):
            data = _check_error(http.get_json(SEARCH_URL, params={
                "engine": "google", "q": f'{ATS_SITES} "{term}"', "num": 10,
                "start": page * 10, "api_key": api_key}))
            for b in parse_discover(data):
                found.setdefault(b.key(), b)
            if not (data.get("serpapi_pagination") or {}).get("next"):
                break
    return list(found.values())


def discover(terms: list[str], api_key: str, companies_path: str | Path,
             max_pages: int = 2) -> FetchResult:
    """Find boards whose postings mention the terms, append new ones to companies.txt,
    and return the jobs from every board found."""
    boards = discover_boards(terms, api_key, max_pages)
    warnings = []
    added = [b.spec for b in boards if append_company(companies_path, b)]
    if added:
        warnings.append(f"added {len(added)} new board(s) to companies.txt: {', '.join(added)}")
    if not boards:
        return FetchResult([], warnings)
    result = ats.fetch_all(boards)
    for job in result.jobs:
        job.flags.append("via discover")
    return FetchResult(result.jobs, warnings + result.warnings)


# ---------- Google for Jobs ----------

def _posted_from_ago(text: str | None, now: datetime | None = None) -> datetime | None:
    m = _AGO.search(text or "")
    if not m:
        return None
    n, unit = int(m[1]), m[2].lower()
    delta = {"minute": timedelta(minutes=n), "hour": timedelta(hours=n), "day": timedelta(days=n),
             "week": timedelta(weeks=n), "month": timedelta(days=30 * n)}[unit]
    return (now or datetime.now(timezone.utc)) - delta


def parse_google_jobs(data: dict, now: datetime | None = None) -> list[Job]:
    jobs = []
    for j in data.get("jobs_results") or []:
        ext = j.get("detected_extensions") or {}
        options = j.get("apply_options") or []
        option_links = [o.get("link") for o in options if o.get("link")]
        boards = [u for u in option_links if not links.is_company_link(u)]
        url = (boards or option_links or [j.get("share_link") or ""])[0]
        location = (j.get("location") or "").strip()
        wfh = ext.get("work_from_home")
        job = Job(
            source="google_jobs",
            title=(j.get("title") or "").strip(),
            company=(j.get("company_name") or "").strip(),
            url=url,
            description=j.get("description") or "",
            location=location,
            remote=True if wfh else ("remote" in location.lower() or None),
            posted=_posted_from_ago(ext.get("posted_at"), now),
            company_url=links.pick_company_link(option_links, j.get("company_name") or ""),
        )
        if j.get("via"):
            job.flags.append(j["via"].strip())
        jobs.append(job)
    return jobs


def google_jobs(terms: list[str], api_key: str, where: str, max_pages: int = 2) -> list[Job]:
    jobs: list[Job] = []
    for term in terms:
        token = None
        for _ in range(max_pages):
            params = {"engine": "google_jobs", "q": term, "location": where, "hl": "en",
                      "api_key": api_key}
            if token:
                params["next_page_token"] = token
            data = _check_error(http.get_json(SEARCH_URL, params=params))
            jobs.extend(parse_google_jobs(data))
            token = (data.get("serpapi_pagination") or {}).get("next_page_token")
            if not token:
                break
    return jobs
