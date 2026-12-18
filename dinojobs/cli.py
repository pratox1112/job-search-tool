"""Command line: `search` (default), `add`, `check`."""

from __future__ import annotations

import argparse
import os
import sys
from functools import partial
from pathlib import Path

from rich.console import Console
from rich.table import Table

from . import output, pipeline, watch
from .boards import append_company, parse_board, read_companies
from .experience import DEGREES
from .match import MODES, search_terms_for
from .pipeline import Options, SourceReport
from .sources import ats, hn, jobspy_src, jsearch, serpapi

ALL_SOURCES = ("jobspy", "gjobs", "jsearch", "hn", "ats", "discover")
# Owner (2026-12-16): search all employers, not a fixed company list, so the company-board source `ats`
# is opt-in. discover spends SerpApi credits and edits companies.txt, so it only runs when asked for too.
DEFAULT_SOURCES = ("jobspy", "gjobs", "jsearch", "hn")
DEFAULT_COMPANIES = "companies.txt"
DEFAULT_WATCHLIST = "watchlist.txt"
COMMANDS = ("search", "watch", "add", "check")


def _csv_list(value: str) -> list[str]:
    return [x.strip() for x in value.split(",") if x.strip()]


def _env(*names: str) -> str | None:
    for n in names:
        if os.environ.get(n):
            return os.environ[n]
    return None


def _add_filter_args(p, days_default: int) -> None:
    """Filters shared by `search` and `watch`."""
    p.add_argument("--max-years", type=int, default=3, help="drop jobs requiring more years (default 3)")
    p.add_argument("--degree", choices=DEGREES, default="ms", help="degree you hold (default ms)")
    p.add_argument("--allow-senior", action="store_true", help="keep Senior/Staff/Lead/... titles")
    p.add_argument("--allow-student-roles", action="store_true",
                   help="keep intern, co-op, student, postdoc and PhD-only titles (dropped by default)")
    p.add_argument("--exclude-title", type=_csv_list, default=[], metavar="WORDS",
                   help="comma-separated words; drop jobs whose title contains any")
    p.add_argument("--location", type=_csv_list, default=[], metavar="PLACES",
                   help="comma-separated substrings to keep (unknown and remote locations are kept)")
    p.add_argument("--remote", action="store_true", help="only remote jobs")
    p.add_argument("--anywhere", action="store_true",
                   help="keep jobs outside the US too (default: drop jobs whose location is clearly outside the US)")
    p.add_argument("--days", type=int, default=days_default,
                   help="only jobs posted in the last N days, when the date is known (0 = any age)")


def _add_output_args(p) -> None:
    p.add_argument("--llm", nargs="?", const="opus", default=None, metavar="MODEL",
                   help="fit check: Claude Code reads each match (degree, years, seniority, fit_rules.txt) "
                        "and drops the ones that don't fit. Optional model: opus (default), sonnet, haiku")
    p.add_argument("--llm-max", type=int, default=40, help="max jobs sent to the LLM (default 40)")
    p.add_argument("--fit-rules", default="fit_rules.txt", help="your extra plain-English fit rules")
    p.add_argument("--show-dropped", action="store_true", help="also print near misses and why")
    p.add_argument("--no-files", action="store_true", help="don't write CSV/HTML")
    p.add_argument("--out-dir", default="results")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="dinojobs",
        description="Find job postings that mention DINOv3 and need <= 3 years of experience.")
    sub = p.add_subparsers(dest="command")

    s = sub.add_parser("search", help="search job sources (default command)")
    # Owner's defaults (2026-12-16): broad keyword search, last 7 days.
    s.add_argument("--mode", choices=MODES, default="broad",
                   help="broad = any one keyword with score >= --min-score (default); "
                        "dino = DINOv3 or DINOv2/DINO; strict = DINOv3 only")
    s.add_argument("--min-score", type=int, default=10, help="minimum score for --mode broad (default 10)")
    _add_filter_args(s, days_default=7)
    s.add_argument("--sources", type=_csv_list, default=None, metavar="LIST",
                   help=f"comma-separated: {','.join(ALL_SOURCES)} or 'all' "
                        f"(default: {','.join(DEFAULT_SOURCES)})")
    s.add_argument("--where", default="United States", help="location for keyword sources")
    s.add_argument("--companies", default=DEFAULT_COMPANIES, help="boards file (default companies.txt)")
    s.add_argument("--hn-months", type=int, default=1, help="how many monthly HN threads to read")
    s.add_argument("--max-pages", type=int, default=2, help="pages per query for SerpApi/JSearch")
    s.add_argument("--results-wanted", type=int, default=50, help="JobSpy results per site and term")
    s.add_argument("--jobspy-sites", type=_csv_list, default=list(jobspy_src.DEFAULT_SITES),
                   help="comma-separated JobSpy sites (default indeed,linkedin; also glassdoor, google, "
                        "zip_recruiter, but those were blocked or gave no descriptions when tested)")
    _add_output_args(s)

    w = sub.add_parser("watch", help="check the companies in watchlist.txt for ML/CV/AI roles that fit")
    w.add_argument("--watchlist", default=DEFAULT_WATCHLIST, help="company list (default watchlist.txt)")
    w.add_argument("--tiers", type=lambda v: [int(x) for x in _csv_list(v)], default=None, metavar="1,2,3",
                   help="only these company tiers (default: all)")
    w.add_argument("--where", default="United States", help="location for companies searched via Indeed")
    _add_filter_args(w, days_default=0)
    _add_output_args(w)

    a = sub.add_parser("add", help="add a Greenhouse/Lever/Ashby board to companies.txt")
    a.add_argument("url", help="careers page URL, job posting URL, or ats:slug")
    a.add_argument("--label", default="", help="company name to show")
    a.add_argument("--companies", default=DEFAULT_COMPANIES)

    c = sub.add_parser("check", help="check that every board in companies.txt responds")
    c.add_argument("--companies", default=DEFAULT_COMPANIES)
    return p


def resolve_sources(requested: list[str] | None) -> tuple[list[str], list[SourceReport]]:
    """Return (active source names, skipped reports). Raises ValueError for unknown names."""
    names = list(DEFAULT_SOURCES) if not requested else (
        list(ALL_SOURCES) if requested == ["all"] else requested)
    unknown = [n for n in names if n not in ALL_SOURCES]
    if unknown:
        raise ValueError(f"unknown source(s): {', '.join(unknown)}; choose from {', '.join(ALL_SOURCES)}")
    active, skipped = [], []
    for name in dict.fromkeys(names):
        reason = None
        if name in ("gjobs", "discover") and not _env("SERPAPI_API_KEY", "SERPAPI_KEY"):
            reason = "no SERPAPI_API_KEY"
        elif name == "jsearch" and not _env("RAPIDAPI_KEY", "JSEARCH_API_KEY"):
            reason = "no RAPIDAPI_KEY"
        elif name == "jobspy" and not jobspy_src.available():
            reason = "python-jobspy not installed"
        if reason:
            skipped.append(SourceReport(name, skipped=reason))
        else:
            active.append(name)
    return active, skipped


def _ats_fetcher(companies: str):
    def fetch():
        boards, problems = read_companies(companies)
        result = ats.fetch_all(boards)
        result.warnings = problems + result.warnings
        return result
    return fetch


def build_fetchers(names: list[str], args) -> dict:
    terms = search_terms_for(args.mode)
    serp_key = _env("SERPAPI_API_KEY", "SERPAPI_KEY")
    rapid_key = _env("RAPIDAPI_KEY", "JSEARCH_API_KEY")
    table = {
        "ats": lambda: _ats_fetcher(args.companies),
        "hn": lambda: partial(hn.fetch, args.hn_months),
        "jobspy": lambda: partial(jobspy_src.fetch, terms, args.where, args.jobspy_sites,
                                  args.results_wanted, args.days),
        "gjobs": lambda: partial(serpapi.google_jobs, terms, serp_key, args.where, args.max_pages),
        "jsearch": lambda: partial(jsearch.fetch, terms, rapid_key, args.where, args.max_pages, args.days),
        "discover": lambda: partial(serpapi.discover, terms, serp_key, args.companies, args.max_pages),
    }
    return {n: table[n]() for n in names}


class SetupError(ValueError):
    """A problem with the requested search (unknown source, unusable --llm) found before fetching."""


def options_from_args(args) -> Options:
    return Options(mode=getattr(args, "mode", "watch"), min_score=getattr(args, "min_score", 10), max_years=args.max_years,
                   degree=args.degree, allow_senior=args.allow_senior,
                   allow_student_roles=args.allow_student_roles, exclude_title=args.exclude_title,
                   location=args.location, remote=args.remote, days=args.days or None,
                   us_only=not args.anywhere)


def make_refine(args):
    if not args.llm:
        return None
    from . import llm
    if not llm.available():
        raise SetupError("--llm needs Claude Code. Install it, or set CLAUDE_CODE_PATH to claude.exe")
    try:
        return llm.make_refiner(args.llm, args.degree, args.max_years, args.allow_senior, args.llm_max,
                                rules_path=args.fit_rules)
    except Exception as exc:  # noqa: BLE001
        raise SetupError(f"Could not set up --llm {args.llm}: {exc}") from exc


WATCH_WORKERS = 3  # companies checked at once; Workday rate-limits busy clients


def run_watch(args, fetcher_factory=None) -> tuple[pipeline.Result, Options, int]:
    """Run the company watch. Returns (result, options, number of NEW roles)."""
    try:
        companies, problems = watch.read_watchlist(args.watchlist)
    except FileNotFoundError as exc:
        raise SetupError(f"{args.watchlist} not found") from exc
    if not companies:
        raise SetupError(f"no companies in {args.watchlist}" + (f": {problems[0]}" if problems else ""))
    refine = make_refine(args)
    opts = options_from_args(args)
    fetchers = (fetcher_factory or watch.build_fetchers)(companies, args.tiers, args.where, args.days or None)
    if not fetchers:
        raise SetupError(f"no companies in tier(s) {args.tiers}")
    result = pipeline.run(fetchers, opts, refine=refine, max_workers=WATCH_WORKERS)
    new = watch.mark_new(result.kept, getattr(args, "seen_file", watch.SEEN_FILE))
    result.kept.sort(key=lambda j: pipeline.sort_key(j, opts))
    if problems:
        result.reports.append(SourceReport(Path(args.watchlist).name, warnings=problems))
    return result, opts, new


def run_search(args) -> tuple[pipeline.Result, Options]:
    """Run one search from parsed `search` arguments. Shared by the CLI and the Streamlit page."""
    try:
        names, skipped = resolve_sources(args.sources)
    except ValueError as exc:
        raise SetupError(str(exc)) from exc

    refine = make_refine(args)
    opts = options_from_args(args)
    fetchers = build_fetchers(names, args)
    result = pipeline.run(fetchers, opts, refine=refine) if fetchers else pipeline.Result([], [], [])
    result.reports.extend(skipped)
    return result, opts


def cmd_watch(args, console: Console) -> int:
    try:
        with console.status("Checking companies… (big employers take a minute each)"):
            result, opts, new = run_watch(args)
    except SetupError as exc:
        console.print(f"[red]{exc}[/red]")
        return 2
    console.print(f"[bold]{new} new role(s)[/bold] since the last check.")
    return _report(result, opts, args, console)


def cmd_search(args, console: Console) -> int:
    if not Path(args.companies).exists() and args.sources and (
            "ats" in args.sources or args.sources == ["all"]):
        console.print(f"[yellow]{args.companies} not found; the ats source will report an error.[/yellow]")
    try:
        with console.status("Searching…"):
            result, opts = run_search(args)
    except SetupError as exc:
        console.print(f"[red]{exc}[/red]")
        return 2
    return _report(result, opts, args, console)


def _report(result, opts, args, console: Console) -> int:
    output.print_sources(console, result.reports)
    if result.kept:
        output.print_jobs(console, result.kept, f"Matches ({len(result.kept)})")
    else:
        console.print("\n[bold]No postings passed every filter.[/bold]")
        if opts.mode == "strict":
            console.print("That is normal in strict mode: few postings name DINOv3 and most are senior. "
                          "Try [cyan]--mode dino[/cyan] or [cyan]--show-dropped[/cyan].")
    if args.show_dropped and result.dropped:
        output.print_jobs(console, [d.job for d in result.dropped], f"Filtered out ({len(result.dropped)})",
                          output.dropped_reasons(result.dropped))
    elif result.dropped:
        console.print(f"[dim]{len(result.dropped)} near miss(es) filtered out; see them with --show-dropped.[/dim]")

    if not args.no_files:
        csv_path, html_path = output.output_paths(args.out_dir, opts.mode)
        output.write_csv(csv_path, result)
        output.write_html(html_path, result, opts)
        console.print(f"\nWrote [cyan]{csv_path}[/cyan] and [cyan]{html_path}[/cyan]")

    ran = [r for r in result.reports if not r.skipped]
    if ran and all(r.error for r in ran):
        console.print("[red]Every source failed. See the Sources table above.[/red]")
        return 1
    return 0


def cmd_add(args, console: Console) -> int:
    try:
        board = parse_board(args.url, args.label)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        return 2
    if append_company(args.companies, board):
        console.print(f"Added [cyan]{board.spec}[/cyan] ({board.name}) to {args.companies}. "
                      "Run [cyan]python -m dinojobs check[/cyan] to confirm it responds.")
    else:
        console.print(f"{board.spec} is already in {args.companies}.")
    return 0


def cmd_check(args, console: Console) -> int:
    try:
        boards, problems = read_companies(args.companies)
    except FileNotFoundError:
        console.print(f"[red]{args.companies} not found[/red]")
        return 2
    for p in problems:
        console.print(f"[yellow]{p}[/yellow]")
    t = Table(title=f"Boards in {args.companies}", title_justify="left")
    t.add_column("board")
    t.add_column("company")
    t.add_column("jobs", justify="right")
    t.add_column("status", overflow="fold")
    failed = 0
    with console.status("Checking boards…"):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=ats.MAX_WORKERS) as pool:
            results = list(pool.map(ats.check_board, boards))
    for board, (ok, n, err) in zip(boards, results):
        failed += not ok
        t.add_row(board.spec, board.name, str(n) if ok else "-",
                  "[green]ok[/green]" if ok else f"[red]{err}[/red]")
    console.print(t)
    console.print(f"{len(boards) - failed}/{len(boards)} boards responded.")
    return 1 if failed or problems else 0


def main(argv: list[str] | None = None, console: Console | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or (argv[0] not in COMMANDS and argv[0] not in ("-h", "--help")):
        argv.insert(0, "search")
    args = build_parser().parse_args(argv)
    console = console or Console()
    return {"search": cmd_search, "watch": cmd_watch, "add": cmd_add,
            "check": cmd_check}[args.command](args, console)
