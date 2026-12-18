"""The normalized job record every source produces."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class Job:
    source: str
    title: str
    company: str
    url: str  # where we found it (job board, aggregator, or the company's own board)
    description: str = ""
    location: str = ""
    remote: bool | None = None
    posted: datetime | None = None
    company_url: str = ""  # the employer's own posting, when known
    # Filled in by the pipeline.
    score: int = 0
    tier: int | None = None
    matched: list[str] = field(default_factory=list)
    years: int | None = None
    flags: list[str] = field(default_factory=list)
    also_on: list[str] = field(default_factory=list)
    priority: int | None = None  # company watch: the company's tier in watchlist.txt
    first_seen: str = ""  # company watch: date this role was first seen (YYYY-MM-DD)
    is_new: bool = False  # company watch: not seen in any earlier check
    fit: str = ""  # LLM fit check: fit / unclear / reject / error / not checked; "" = not run


@dataclass
class FetchResult:
    """What a fetcher may return instead of a bare list: jobs plus non-fatal warnings."""

    jobs: list[Job]
    warnings: list[str] = field(default_factory=list)


def parse_iso(value) -> datetime | None:
    """Parse an ISO-8601 timestamp into an aware UTC datetime. Returns None if unparseable."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def from_epoch_ms(value) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None
