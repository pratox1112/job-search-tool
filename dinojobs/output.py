"""Terminal tables (rich), CSV and a light/dark HTML report."""

from __future__ import annotations

import csv
import html
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from .models import Job
from .pipeline import Dropped, Options, Result, SourceReport

CSV_FIELDS = ["status", "url", "company_url", "posted", "title", "company", "location", "remote", "years",
              "fit", "reason", "flags", "matched", "source", "also_on", "score", "tier"]


def _years(job: Job) -> str:
    return "?" if job.years is None else str(job.years)


def _posted(job: Job) -> str:
    return job.posted.date().isoformat() if job.posted else ""


def _remote(job: Job) -> str:
    return {True: "yes", False: "no", None: ""}[job.remote]


# ---------- terminal ----------

def print_sources(console: Console, reports: list[SourceReport]) -> None:
    t = Table(title="Sources", title_justify="left", show_lines=False)
    t.add_column("source")
    t.add_column("fetched", justify="right")
    t.add_column("matched", justify="right")
    t.add_column("kept", justify="right")
    t.add_column("time", justify="right")
    t.add_column("status", overflow="fold")
    for r in reports:
        if r.skipped:
            status = f"[dim]skipped: {escape(r.skipped)}[/dim]"
        elif r.error:
            status = f"[red]error: {escape(r.error)}[/red]"
        elif r.fetched == 0:
            status = "[yellow]0 jobs fetched[/yellow]"
        else:
            status = "[green]ok[/green]"
        if r.warnings:
            status += "\n" + "\n".join(f"[yellow]warning: {escape(w)}[/yellow]" for w in r.warnings)
        dash = r.skipped is not None
        t.add_row(r.name, "-" if dash else str(r.fetched), "-" if dash else str(r.matched),
                  "-" if dash else str(r.kept), "" if dash else f"{r.seconds:.1f}s", status)
    console.print(t)


def print_jobs(console: Console, jobs: list[Job], title: str, reasons: list[str] | None = None) -> None:
    t = Table(title=title, title_justify="left", show_lines=True)
    t.add_column("#", justify="right")
    t.add_column("score", justify="right")
    t.add_column("title / company", overflow="fold", ratio=3)
    t.add_column("location", overflow="fold", ratio=2)
    t.add_column("yrs", justify="right")
    t.add_column("source", overflow="fold")
    t.add_column("notes" if reasons is None else "why dropped", overflow="fold", ratio=2)
    for i, job in enumerate(jobs, 1):
        title_cell = f"[bold][link={escape(job.url)}]{escape(job.title)}[/link][/bold]\n{escape(job.company)}"
        title_cell += f"\n[dim]{escape(job.url)}[/dim]"
        source = job.source + (f"\n[dim]also: {', '.join(job.also_on)}[/dim]" if job.also_on else "")
        notes = reasons[i - 1] if reasons is not None else "; ".join(job.flags)
        yrs = _years(job)
        if job.years is None:
            yrs = f"[yellow]{yrs}[/yellow]"
        t.add_row(str(i), f"{job.score}\n[dim]T{job.tier}[/dim]", title_cell,
                  escape(job.location or ("remote" if job.remote else "")), yrs, source,
                  escape(notes) + (f"\n[dim]{escape(', '.join(job.matched))}[/dim]" if job.matched else ""))
    console.print(t)


# ---------- files ----------

def output_paths(out_dir: str | Path, mode: str, when: datetime | None = None) -> tuple[Path, Path]:
    stamp = (when or datetime.now()).strftime("%Y%m%d-%H%M")
    base = Path(out_dir) / f"dino_jobs_{mode}_{stamp}"
    return base.with_suffix(".csv"), base.with_suffix(".html")


def _row(job: Job, status: str, reason: str = "") -> dict:
    return {
        "status": status, "tier": job.tier or "", "score": job.score, "title": job.title,
        "company": job.company, "location": job.location, "remote": _remote(job),
        "years": "" if job.years is None else job.years, "fit": job.fit, "flags": "; ".join(job.flags),
        "matched": ", ".join(job.matched), "source": job.source, "also_on": ", ".join(job.also_on),
        "posted": _posted(job), "url": job.url, "company_url": job.company_url, "reason": reason,
    }


def write_csv(path: str | Path, result: Result, include_dropped: bool = True) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        w.writeheader()
        for job in result.kept:
            w.writerow(_row(job, "kept"))
        if include_dropped:
            for d in result.dropped:
                w.writerow(_row(d.job, "dropped", d.reason))
    return path


_CSS = """
:root { color-scheme: light dark; --bg:#fff; --fg:#1b1b1f; --muted:#6b6b76; --line:#e4e4ea;
  --accent:#2f5bd3; --chip:#eef1fb; --warn:#a15c00; --bad:#b3261e; }
@media (prefers-color-scheme: dark) { :root { --bg:#141418; --fg:#e8e8ee; --muted:#9a9aa6;
  --line:#2c2c34; --accent:#8fb0ff; --chip:#22263a; --warn:#f0b35a; --bad:#ff8a80; } }
* { box-sizing: border-box; }
body { margin: 0; padding: 32px; background: var(--bg); color: var(--fg);
  font: 14px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
h1 { font-size: 22px; margin: 0 0 4px; } h2 { font-size: 16px; margin: 32px 0 8px; }
.meta { color: var(--muted); margin-bottom: 16px; }
table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; vertical-align: top; padding: 8px 10px; border-bottom: 1px solid var(--line); }
th { font-weight: 600; color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .03em; }
td.num { text-align: right; font-variant-numeric: tabular-nums; }
a { color: var(--accent); text-decoration: none; } a:hover { text-decoration: underline; }
.co { color: var(--muted); }
.chip { display: inline-block; background: var(--chip); border-radius: 999px; padding: 0 8px;
  margin: 2px 4px 0 0; font-size: 12px; }
.warn { color: var(--warn); } .bad { color: var(--bad); }
details { margin-top: 24px; } summary { cursor: pointer; font-weight: 600; }
.empty { padding: 16px; border: 1px dashed var(--line); border-radius: 8px; color: var(--muted); }
"""


def _link(url: str) -> str:
    """A link labelled with its site name, or a dash when there is none."""
    if not url:
        return '<span class="co">-</span>'
    site = urlparse(url).netloc.removeprefix("www.") or url
    return f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{html.escape(site)}</a>'


def _job_rows(jobs: list[Job], reasons: list[str] | None = None) -> str:
    e = html.escape
    rows = []
    for i, j in enumerate(jobs, 1):
        chips = "".join(f'<span class="chip">{e(m)}</span>' for m in j.matched)
        yrs = ('<span class="warn" title="experience not stated">?</span>' if j.years is None
               else str(j.years))
        src = e(j.source) + (f'<br><span class="co">also: {e(", ".join(j.also_on))}</span>' if j.also_on else "")
        last = (f'<span class="bad">{e(reasons[i - 1])}</span>' if reasons is not None
                else e("; ".join(j.flags)))
        loc = e(j.location or ("Remote" if j.remote else ""))
        rows.append(
            f"<tr><td class=num>{i}</td><td>{_link(j.url)}</td><td>{_link(j.company_url)}</td>"
            f"<td>{e(_posted(j))}</td>"
            f'<td><a href="{e(j.company_url or j.url, quote=True)}" target="_blank" rel="noopener">{e(j.title)}</a>'
            f"<br><span class=co>{e(j.company)}</span><br>{chips}</td>"
            f"<td>{loc}</td><td class=num>{yrs}</td><td>{src}</td>"
            f"<td>{last}</td><td class=num>{j.score}<br><span class=co>T{j.tier}</span></td></tr>")
    return "\n".join(rows)


def _table(jobs: list[Job], reasons: list[str] | None = None) -> str:
    last = "Why dropped" if reasons is not None else "Notes"
    return ("<table><thead><tr><th>#</th><th>Found on</th><th>Company page</th><th>Posted</th><th>Role</th>"
            f"<th>Location</th><th>Yrs</th><th>Source</th><th>{last}</th><th>Score</th></tr></thead><tbody>"
            f"{_job_rows(jobs, reasons)}</tbody></table>")


def write_html(path: str | Path, result: Result, opts: Options, when: datetime | None = None) -> Path:
    e = html.escape
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    when = when or datetime.now()
    src_rows = []
    for r in result.reports:
        status = (f"skipped: {e(r.skipped)}" if r.skipped else
                  f'<span class="bad">error: {e(r.error)}</span>' if r.error else
                  '<span class="warn">0 jobs fetched</span>' if r.fetched == 0 else "ok")
        status += "".join(f'<br><span class="warn">warning: {e(w)}</span>' for w in r.warnings)
        nums = ("<td class=num>-</td>" * 3 if r.skipped else
                f"<td class=num>{r.fetched}</td><td class=num>{r.matched}</td><td class=num>{r.kept}</td>")
        src_rows.append(f"<tr><td>{e(r.name)}</td>{nums}<td>{status}</td></tr>")
    filters = (f"mode {opts.mode} · max {opts.max_years} yrs · degree {opts.degree.upper()} · "
               f"senior titles {'allowed' if opts.allow_senior else 'dropped'}")
    if opts.location:
        filters += f" · location {e(', '.join(opts.location))}"
    if opts.remote:
        filters += " · remote only"
    if opts.days:
        filters += f" · last {opts.days} days"
    kept = (_table(result.kept) if result.kept else
            '<div class="empty">No postings passed every filter. With <code>--mode strict</code> this is '
            "common: few postings name DINOv3 and most are senior. Try <code>--mode dino</code> or look at "
            "the filtered-out list below.</div>")
    dropped = ""
    if result.dropped:
        dropped = (f"<details><summary>Filtered out ({len(result.dropped)})</summary>"
                   f"{_table([d.job for d in result.dropped], [d.reason for d in result.dropped])}</details>")
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>DINO jobs · {e(opts.mode)} · {when:%Y-%m-%d %H:%M}</title><style>{_CSS}</style></head>
<body>
<h1>DINO job search</h1>
<div class="meta">{when:%Y-%m-%d %H:%M} · {filters} · {len(result.kept)} kept, {len(result.dropped)} filtered out</div>
{kept}
<h2>Sources</h2>
<table><thead><tr><th>Source</th><th>Fetched</th><th>Matched</th><th>Kept</th><th>Status</th></tr></thead>
<tbody>{''.join(src_rows)}</tbody></table>
{dropped}
</body></html>
"""
    path.write_text(doc, encoding="utf-8")
    return path


def dropped_reasons(dropped: list[Dropped]) -> list[str]:
    return [d.reason for d in dropped]
