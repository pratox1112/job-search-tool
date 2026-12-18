"""Board specs ("greenhouse:physicsx") and URLs, plus reading/appending companies.txt."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ATS_NAMES = ("greenhouse", "lever", "lever_eu", "ashby")
_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_SPEC = re.compile(r"^(greenhouse|lever|lever[_-]eu|ashby)\s*:\s*(\S+)$", re.I)


@dataclass(frozen=True)
class Board:
    ats: str
    slug: str
    label: str = ""

    @property
    def spec(self) -> str:
        return f"{self.ats}:{self.slug}"

    @property
    def name(self) -> str:
        return self.label or self.slug.replace("-", " ").replace("_", " ").title()

    def key(self) -> str:
        return self.spec.lower()


def _board(ats: str, slug: str, label: str = "") -> Board:
    slug = slug.strip().strip("/")
    if not _SLUG.match(slug):
        raise ValueError(f"invalid board slug {slug!r}")
    return Board(ats, slug, label)


def parse_board(text: str, label: str = "") -> Board:
    """Accept 'ats:slug' or a Greenhouse / Lever / Ashby careers or job URL."""
    raw = (text or "").strip()
    m = _SPEC.match(raw)
    if m:
        return _board(m[1].lower().replace("-", "_"), m[2], label)

    url = raw if "://" in raw else "https://" + raw
    parsed = urlparse(url)
    host = parsed.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    parts = [p for p in parsed.path.split("/") if p]
    query = parse_qs(parsed.query)

    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io",
                "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"):
        # EU-hosted boards are still served by boards-api.greenhouse.io (checked live with physicsx).
        if "for" in query:
            return _board("greenhouse", query["for"][0], label)
        if parts and parts[0] != "embed":
            return _board("greenhouse", parts[0], label)
    elif host == "boards-api.greenhouse.io":
        if len(parts) >= 3 and parts[:2] == ["v1", "boards"]:
            return _board("greenhouse", parts[2], label)
    elif host in ("jobs.lever.co", "jobs.eu.lever.co"):
        if parts:
            return _board("lever_eu" if ".eu." in host else "lever", parts[0], label)
    elif host in ("api.lever.co", "api.eu.lever.co"):
        if len(parts) >= 3 and parts[:2] == ["v0", "postings"]:
            return _board("lever_eu" if ".eu." in host else "lever", parts[2], label)
    elif host == "jobs.ashbyhq.com":
        if parts:
            return _board("ashby", parts[0], label)
    elif host == "api.ashbyhq.com":
        if len(parts) >= 3 and parts[:2] == ["posting-api", "job-board"]:
            return _board("ashby", parts[2], label)

    raise ValueError(
        f"not a Greenhouse, Lever or Ashby board: {raw!r}. "
        "If the company hosts its own careers page, paste the link of one of its job postings instead."
    )


def read_companies(path: str | Path) -> tuple[list[Board], list[str]]:
    """Return (boards, problems). A bad line is reported, never fatal."""
    boards: list[Board] = []
    problems: list[str] = []
    seen: set[str] = set()
    for lineno, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        spec, _, comment = line.partition("#")
        spec = spec.strip()
        if not spec:
            continue
        try:
            board = parse_board(spec, comment.strip())
        except ValueError as exc:
            problems.append(f"{Path(path).name} line {lineno}: {exc}")
            continue
        if board.key() not in seen:
            seen.add(board.key())
            boards.append(board)
    return boards, problems


def append_company(path: str | Path, board: Board) -> bool:
    """Append a board to companies.txt. Returns False if it is already listed."""
    path = Path(path)
    if path.exists():
        existing, _ = read_companies(path)
        if any(b.key() == board.key() for b in existing):
            return False
        text = path.read_text(encoding="utf-8")
    else:
        text = ""
    line = f"{board.spec:<34}  # {board.name}\n"
    if text and not text.endswith("\n"):
        line = "\n" + line
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line)
    return True
