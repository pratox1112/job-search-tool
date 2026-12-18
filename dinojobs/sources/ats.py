"""Greenhouse, Lever (US + EU) and Ashby public job-board APIs."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from .. import http
from ..boards import Board
from ..models import FetchResult, Job, from_epoch_ms, parse_iso
from ..text import html_to_text

GREENHOUSE_URL = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
LEVER_URLS = {
    "lever": "https://api.lever.co/v0/postings/{slug}",
    "lever_eu": "https://api.eu.lever.co/v0/postings/{slug}",
}
ASHBY_URL = "https://api.ashbyhq.com/posting-api/job-board/{slug}"
LEVER_PAGE = 100
LEVER_MAX_PAGES = 30
MAX_WORKERS = 8


# ---------- parsers (pure: payload in, jobs out) ----------

def parse_greenhouse(data: dict, board: Board) -> list[Job]:
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        raise http.HTTPError("unexpected Greenhouse response: no 'jobs' list")
    jobs = []
    for j in data["jobs"]:
        loc = j.get("location") or {}
        jobs.append(Job(
            source="greenhouse",
            title=(j.get("title") or "").strip(),
            company=(j.get("company_name") or board.name).strip(),
            url=j.get("absolute_url") or "",
            description=html_to_text(j.get("content")),
            location=(loc.get("name") if isinstance(loc, dict) else str(loc or "")).strip(),
            posted=parse_iso(j.get("first_published")) or parse_iso(j.get("updated_at")),
        ))
    return jobs


def _lever_description(p: dict) -> str:
    parts = [p.get("descriptionPlain") or html_to_text(p.get("description"))]
    for block in p.get("lists") or []:
        heading = (block.get("text") or "").strip()
        body = html_to_text(block.get("content"))
        parts.append(f"{heading}:\n{body}" if heading else body)
    parts.append(p.get("additionalPlain") or html_to_text(p.get("additional")))
    return "\n\n".join(x.strip() for x in parts if x and x.strip())


def parse_lever(postings: list, board: Board) -> list[Job]:
    if not isinstance(postings, list):
        raise http.HTTPError("unexpected Lever response: expected a list of postings")
    jobs = []
    for p in postings:
        cats = p.get("categories") or {}
        all_locs = [x for x in (cats.get("allLocations") or []) if x]
        location = " / ".join(all_locs) if len(all_locs) > 1 else (cats.get("location") or "")
        wt = (p.get("workplaceType") or "").lower()
        remote = None if wt in ("", "unspecified") else wt == "remote"
        jobs.append(Job(
            source="lever",
            title=(p.get("text") or "").strip(),
            company=board.name,
            url=p.get("hostedUrl") or "",
            description=_lever_description(p),
            location=location.strip(),
            remote=remote,
            posted=from_epoch_ms(p.get("createdAt")),
        ))
    return jobs


def _ashby_location(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("location", "locationName", "name"):
            if isinstance(value.get(key), str):
                return value[key]
    return ""


def parse_ashby(data: dict, board: Board) -> list[Job]:
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        raise http.HTTPError("unexpected Ashby response: no 'jobs' list")
    jobs = []
    for j in data["jobs"]:
        if j.get("isListed") is False:
            continue
        locs = [_ashby_location(j.get("location"))]
        locs += [_ashby_location(x) for x in j.get("secondaryLocations") or []]
        locs = list(dict.fromkeys(x.strip() for x in locs if x and x.strip()))
        remote = j.get("isRemote")
        if remote is None and isinstance(j.get("workplaceType"), str):
            remote = j["workplaceType"].lower() == "remote"
        jobs.append(Job(
            source="ashby",
            title=(j.get("title") or "").strip(),
            company=board.name,
            url=j.get("jobUrl") or j.get("applyUrl") or "",
            description=j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml")),
            location=" / ".join(locs),
            remote=remote if isinstance(remote, bool) else None,
            posted=parse_iso(j.get("publishedAt")),
        ))
    return jobs


# ---------- fetchers ----------

def fetch_greenhouse(board: Board) -> list[Job]:
    data = http.get_json(GREENHOUSE_URL.format(slug=board.slug), params={"content": "true"})
    return parse_greenhouse(data, board)


def fetch_lever(board: Board) -> list[Job]:
    url = LEVER_URLS[board.ats].format(slug=board.slug)
    postings: list = []
    for page in range(LEVER_MAX_PAGES):
        batch = http.get_json(url, params={"mode": "json", "skip": page * LEVER_PAGE, "limit": LEVER_PAGE})
        if not isinstance(batch, list):
            raise http.HTTPError("unexpected Lever response: expected a list of postings")
        postings.extend(batch)
        if len(batch) < LEVER_PAGE:
            break
    return parse_lever(postings, board)


def fetch_ashby(board: Board) -> list[Job]:
    data = http.get_json(ASHBY_URL.format(slug=board.slug))
    return parse_ashby(data, board)


def fetch_board(board: Board) -> list[Job]:
    if board.ats == "greenhouse":
        return fetch_greenhouse(board)
    if board.ats in LEVER_URLS:
        return fetch_lever(board)
    if board.ats == "ashby":
        return fetch_ashby(board)
    raise ValueError(f"unsupported ATS {board.ats!r}")


def check_board(board: Board) -> tuple[bool, int, str]:
    """(ok, number of jobs, error message)."""
    try:
        return True, len(fetch_board(board)), ""
    except Exception as exc:  # noqa: BLE001 - reported to the user
        return False, 0, str(exc) or type(exc).__name__


def fetch_all(boards: list[Board], workers: int = MAX_WORKERS) -> FetchResult:
    """Fetch every board in parallel (at most 8 threads). A failing board becomes a warning;
    only if every board fails does the whole source fail."""
    if not boards:
        raise ValueError("no boards to fetch (companies.txt is empty?)")
    jobs: list[Job] = []
    warnings: list[str] = []

    def one(board: Board):
        try:
            return board, fetch_board(board), None
        except Exception as exc:  # noqa: BLE001
            return board, [], str(exc) or type(exc).__name__

    with ThreadPoolExecutor(max_workers=min(workers, MAX_WORKERS)) as pool:
        for board, got, err in pool.map(one, boards):
            if err:
                warnings.append(f"{board.spec}: {err}")
            jobs.extend(got)
    if len(warnings) == len(boards):
        raise RuntimeError(f"all {len(boards)} boards failed; first error: {warnings[0]}")
    return FetchResult(jobs, warnings)
