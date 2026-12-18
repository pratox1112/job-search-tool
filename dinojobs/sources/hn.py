"""Hacker News "Ask HN: Who is hiring?" threads, via the Algolia HN API."""

from __future__ import annotations

import re

from .. import http
from ..models import Job, parse_iso
from ..text import html_to_text

SEARCH_URL = "https://hn.algolia.com/api/v1/search_by_date"
ITEM_URL = "https://hn.algolia.com/api/v1/items/{id}"
HN_ITEM = "https://news.ycombinator.com/item?id={id}"

ROLE_RE = re.compile(
    r"\b(engineer|scientist|researcher|developer|intern|ml|machine learning|research|computer vision"
    r"|perception|founding|software|data|ai)\b", re.I)
LOC_RE = re.compile(
    r"\b(remote|onsite|on-site|hybrid|in-office|usa|u\.s\.|us|uk|eu|nyc|sf|bay area|london|berlin"
    r"|paris|boston|seattle|new york|san francisco|toronto)\b|,\s*[A-Z]{2}\b", re.I)


def find_threads(months: int = 1) -> list[tuple[str, str]]:
    """Latest `months` "Who is hiring?" threads as (id, title), newest first."""
    data = http.get_json(SEARCH_URL, params={"tags": "story,author_whoishiring", "hitsPerPage": 30})
    hits = data.get("hits") if isinstance(data, dict) else None
    if not isinstance(hits, list):
        raise http.HTTPError("unexpected HN Algolia response: no 'hits' list")
    threads = [(str(h.get("objectID")), h.get("title") or "") for h in hits
               if "who is hiring" in (h.get("title") or "").lower()]
    return threads[:max(1, months)]


def parse_comment(child: dict) -> Job | None:
    text = html_to_text(child.get("text"))
    if not text or not child.get("author"):
        return None  # deleted / dead comment
    first = text.splitlines()[0]
    parts = [p.strip() for p in first.split("|") if p.strip()]
    if len(parts) >= 2:
        company = parts[0]
        rest = parts[1:]
        title = next((p for p in rest if ROLE_RE.search(p)), rest[0])
        location = next((p for p in rest if p is not title and LOC_RE.search(p)), "")
    else:
        company, title, location = first[:60], "(see post)", ""
    return Job(
        source="hn",
        title=title[:120],
        company=company[:80],
        url=HN_ITEM.format(id=child.get("id")),
        description=text,
        location=location[:80],
        remote=True if "remote" in first.lower() else None,
        posted=parse_iso(child.get("created_at")),
    )


def parse_thread(item: dict) -> list[Job]:
    if not isinstance(item, dict) or not isinstance(item.get("children"), list):
        raise http.HTTPError("unexpected HN item response: no 'children' list")
    return [j for j in (parse_comment(c) for c in item["children"]) if j]


def fetch(months: int = 1) -> list[Job]:
    threads = find_threads(months)
    if not threads:
        raise http.HTTPError("no 'Who is hiring?' thread found")
    jobs: list[Job] = []
    for thread_id, _ in threads:
        jobs.extend(parse_thread(http.get_json(ITEM_URL.format(id=thread_id))))
    return jobs
