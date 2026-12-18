"""JSearch on RapidAPI (API version v5). Costs money per request, so tests never call it.

v5 (checked live 2026-12-16): the endpoint is /search-v2 (the old /search returns 404), and the
response is {"status", "parameters", "data": {"jobs": [...], "cursor": "..."}}. Paging passes the
returned cursor back as the `cursor` parameter. Job fields (job_title, employer_name, ...) are unchanged.
"""

from __future__ import annotations

from .. import http, links
from ..models import Job, parse_iso

URL = "https://jsearch.p.rapidapi.com/search-v2"
HOST = "jsearch.p.rapidapi.com"


def _date_posted(days: int | None) -> str:
    if not days:
        return "all"
    if days <= 1:
        return "today"
    if days <= 3:
        return "3days"
    if days <= 7:
        return "week"
    if days <= 31:
        return "month"
    return "all"


def _jobs_and_cursor(data) -> tuple[list, str | None]:
    """v5: data = {"jobs": [...], "cursor": ...}. Older versions: data = [...]."""
    if not isinstance(data, dict):
        raise http.HTTPError(f"unexpected JSearch response: {str(data)[:200]}")
    payload = data.get("data")
    if isinstance(payload, dict) and isinstance(payload.get("jobs"), list):
        return payload["jobs"], payload.get("cursor") or None
    if isinstance(payload, list):
        return payload, None
    raise http.HTTPError(f"unexpected JSearch response: {str(data)[:200]}")


def parse(data: dict) -> list[Job]:
    items, _ = _jobs_and_cursor(data)
    jobs = []
    for j in items:
        place = ", ".join(x for x in (j.get("job_city"), j.get("job_state"), j.get("job_country")) if x)
        location = j.get("job_location") or place
        job = Job(
            source="jsearch",
            title=(j.get("job_title") or "").strip(),
            company=(j.get("employer_name") or "").strip(),
            url=j.get("job_apply_link") or "",
            description=j.get("job_description") or "",
            location=location.strip(),
            remote=j.get("job_is_remote") if isinstance(j.get("job_is_remote"), bool) else None,
            posted=parse_iso(j.get("job_posted_at_datetime_utc")),
        )
        options = [o.get("apply_link") for o in (j.get("apply_options") or []) if o.get("apply_link")]
        job.company_url = links.pick_company_link([job.url, *options], job.company)
        if j.get("job_publisher"):
            job.flags.append(f"via {j['job_publisher']}")
        jobs.append(job)
    return jobs


def fetch(terms: list[str], api_key: str, where: str, pages: int = 1, days: int | None = None) -> list[Job]:
    """One request per page per term; follows the v5 cursor for up to `pages` pages."""
    headers = {"X-RapidAPI-Key": api_key, "X-RapidAPI-Host": HOST}
    jobs: list[Job] = []
    for term in terms:
        cursor = None
        for _ in range(max(1, pages)):
            params = {"query": f"{term} in {where}", "date_posted": _date_posted(days)}
            if cursor:
                params["cursor"] = cursor
            data = http.get_json(URL, headers=headers, params=params)
            jobs.extend(parse(data))
            _, cursor = _jobs_and_cursor(data)
            if not cursor:
                break
    return jobs
