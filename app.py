"""Streamlit page for dino-job-search. Local only, and it searches only when you press the button.

    streamlit run app.py
"""

from __future__ import annotations

import os
import tempfile
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from dinojobs import cli, output, watch
from dinojobs.boards import append_company, parse_board, read_companies
from dinojobs.experience import DEGREES, find_mentions
from dinojobs.match import MODES
from dinojobs.models import Job
from dinojobs.sources import ats, jobspy_src

ROOT = Path(__file__).resolve().parent
COMPANIES = ROOT / "companies.txt"
RESULTS = ROOT / "results"
KEY_VARS = {"SERPAPI_API_KEY": "SerpApi key (gjobs, discover)", "RAPIDAPI_KEY": "RapidAPI key (jsearch)",
}
FIT_RULES = ROOT / "fit_rules.txt"
WATCHLIST = ROOT / "watchlist.txt"

st.set_page_config(page_title="Job search", page_icon="🦖", layout="wide")


# ---------- helpers ----------

def jobs_frame(jobs: list[Job], reasons: list[str] | None = None) -> pd.DataFrame:
    rows = []
    for j in jobs:
        row = {
            "url": j.url, "company_url": j.company_url or None,
            "posted": j.posted.date() if j.posted else None,
            "title": j.title, "company": j.company,
            "location": j.location or ("Remote" if j.remote else ""),
            "yrs": j.years, "fit": j.fit,
            "source": j.source + (f" (+{', '.join(j.also_on)})" if j.also_on else ""),
            "notes": "; ".join(j.flags), "matched": ", ".join(j.matched),
            "score": j.score, "tier": j.tier,
        }
        if j.priority is not None:  # company watch
            row = {"new": "NEW" if j.is_new else "", "company tier": j.priority, **row, "first seen": j.first_seen}
        if reasons is not None:
            front = {k: row.pop(k) for k in ("url", "company_url", "posted")}
            row = {**front, "why dropped": reasons[len(rows)], **row}
        rows.append(row)
    return pd.DataFrame(rows)


JOB_COLUMNS = {
    "score": st.column_config.NumberColumn("score", width="small"),
    "tier": st.column_config.NumberColumn("tier", width="small", help="1 = DINOv3, 2 = DINOv2/DINO, 3-4 = supporting terms"),
    "yrs": st.column_config.NumberColumn("yrs", width="small", help="Required years for your degree; empty = not stated"),
    "posted": st.column_config.DateColumn("posted"),
    "url": st.column_config.LinkColumn("found on", display_text=r"https?://(?:www\.)?([^/]+)",
                                       help="The site the job was found on"),
    "company_url": st.column_config.LinkColumn("company page", display_text=r"https?://(?:www\.)?([^/]+)",
                                               help="The employer's own posting; empty when no source gave one"),
    "title": st.column_config.TextColumn("title", width="large"),
}


def filter_frame(df: pd.DataFrame, query: str) -> pd.DataFrame:
    if not query or df.empty:
        return df
    q = query.lower()
    mask = df.astype(str).apply(lambda col: col.str.lower().str.contains(q, regex=False)).any(axis=1)
    return df[mask]


def show_jobs(jobs: list[Job], key: str, reasons: list[str] | None = None) -> None:
    if not jobs:
        return
    query = st.text_input("Filter these rows", key=f"{key}_q", placeholder="company, title, location, keyword…")
    df = jobs_frame(jobs, reasons)
    view = filter_frame(df, query)
    event = st.dataframe(view, hide_index=True, width="stretch", column_config=JOB_COLUMNS,
                         on_select="rerun", selection_mode="single-row", key=f"{key}_table")
    st.caption(f"{len(view)} of {len(df)} rows. Select a row to see the posting text and the experience evidence.")
    picked = event.selection.rows if event and event.selection else []
    if picked:
        show_detail(jobs[view.index[picked[0]]], reasons[view.index[picked[0]]] if reasons else None)


def show_detail(job: Job, reason: str | None) -> None:
    with st.container(border=True):
        st.subheader(job.title)
        st.markdown(f"**{job.company}** · {job.location or 'location not given'} · "
                    f"[found on ↗]({job.url})" + (f" · [company page ↗]({job.company_url})" if job.company_url else ""))
        if reason:
            st.warning(f"Dropped: {reason}")
        cols = st.columns(4)
        cols[0].metric("Score", job.score)
        cols[1].metric("Tier", job.tier if job.tier else "-")
        cols[2].metric("Required yrs", job.years if job.years is not None else "not stated")
        cols[3].metric("Source", job.source)
        if job.matched:
            st.markdown("**Matched terms:** " + ", ".join(f"`{m}`" for m in job.matched))
        mentions = find_mentions(job.description)
        st.markdown("**Experience mentions found**")
        if mentions:
            st.dataframe(pd.DataFrame([{
                "years": m.years, "up to": m.upper, "degree": ", ".join(m.degrees).upper() or "any",
                "kind": "preferred" if m.preferred else "required", "context": m.snippet,
            } for m in mentions]), hide_index=True, width="stretch")
        else:
            st.caption("None: the posting doesn't state a number of years near the word \"experience\".")
        with st.expander("Full posting text"):
            st.text(job.description or "(no description)")


def build_downloads(result, opts) -> tuple[bytes, bytes]:
    with tempfile.TemporaryDirectory() as tmp:
        csv_path, html_path = output.output_paths(tmp, opts.mode)
        output.write_csv(csv_path, result)
        output.write_html(html_path, result, opts)
        return csv_path.read_bytes(), html_path.read_bytes()


def sources_frame(reports) -> pd.DataFrame:
    rows = []
    for r in reports:
        status = (f"skipped: {r.skipped}" if r.skipped else f"error: {r.error}" if r.error
                  else "0 jobs fetched" if r.fetched == 0 else "ok")
        if r.warnings:
            status += " | warnings: " + "; ".join(r.warnings)
        rows.append({"source": r.name,
                     "fetched": None if r.skipped else r.fetched,
                     "matched": None if r.skipped else r.matched,
                     "kept": None if r.skipped else r.kept,
                     "seconds": None if r.skipped else round(r.seconds, 1),
                     "status": status})
    return pd.DataFrame(rows)


# ---------- shared controls ----------

def filter_controls(key: str, defaults) -> dict:
    """Filters both searches share. Widgets get a per-search key so the two forms stay independent."""
    v = {}
    v["max_years"] = st.slider("Max required years", 0, 10, defaults.max_years, key=f"{key}_years")
    v["degree"] = st.selectbox("Your degree", DEGREES, index=DEGREES.index(defaults.degree),
                               format_func=str.upper, key=f"{key}_degree")
    v["allow_senior"] = st.checkbox("Keep Senior / Staff / Lead titles", key=f"{key}_senior")
    v["allow_student"] = st.checkbox("Keep intern / postdoc / PhD-only titles", key=f"{key}_student")
    v["exclude_title"] = st.text_input("Exclude title words (comma-separated)", placeholder="specialist, sales",
                                       key=f"{key}_excl")
    v["location"] = st.text_input("Location contains (comma-separated)", placeholder="Boston, NY, Remote",
                                  help="Jobs with no location, and remote jobs, are always kept.", key=f"{key}_loc")
    v["us_only"] = st.checkbox("United States only", value=True, key=f"{key}_us",
                               help="Drops jobs whose location is clearly outside the US. Jobs with no location, "
                                    "or just 'Remote', are kept.")
    v["remote"] = st.checkbox("Remote only", key=f"{key}_remote")
    v["days"] = st.number_input("Posted in the last N days (0 = any)", 0, 365, defaults.days or 0,
                                help="Jobs whose post date is unknown are kept.", key=f"{key}_days")
    st.markdown("**LLM fit check** (Claude Code)")
    v["use_llm"] = st.checkbox("Have Claude read each match and drop poor fits", key=f"{key}_llm",
                               help="Checks: accepts your degree (not PhD-only), years, seniority, plus your "
                                    "rules in fit_rules.txt. Uses your Claude Code login. Answers are cached.")
    v["llm_model"] = st.selectbox("Model", ["opus", "sonnet", "haiku"], key=f"{key}_model",
                                  help="opus judges best; haiku is fastest and uses the least of your plan")
    v["llm_max"] = st.number_input("Max jobs to check", 1, 500, 40, key=f"{key}_llmmax")
    v["save"] = st.checkbox("Also save CSV + HTML to results/", value=True, key=f"{key}_save")
    return v


def apply_filters(args, v: dict) -> None:
    args.max_years, args.degree = int(v["max_years"]), v["degree"]
    args.allow_senior, args.allow_student_roles = v["allow_senior"], v["allow_student"]
    args.exclude_title, args.location = cli._csv_list(v["exclude_title"]), cli._csv_list(v["location"])
    args.remote, args.days = v["remote"], int(v["days"]) or None
    args.anywhere = not v["us_only"]
    args.llm = v["llm_model"] if v["use_llm"] else None
    args.llm_max, args.fit_rules = int(v["llm_max"]), str(FIT_RULES)


def save_run(key: str, result, opts, save: bool, **extra) -> None:
    state = dict(result=result, opts=opts, ran_at=datetime.now(), saved=None, **extra)
    if save:
        csv_path, html_path = output.output_paths(RESULTS, opts.mode)
        output.write_csv(csv_path, result)
        output.write_html(html_path, result, opts)
        state["saved"] = (csv_path, html_path)
    st.session_state[f"{key}_run"] = state


def show_results(key: str, empty_hint: str) -> None:
    run = st.session_state.get(f"{key}_run")
    if run is None:
        st.info(empty_hint)
        return
    result, opts = run["result"], run["opts"]
    is_watch = opts.mode == "watch"
    ran = [r for r in result.reports if not r.skipped]
    c = st.columns(5 if is_watch else 4)
    c[0].metric("Matches", len(result.kept))
    c[1].metric("Near misses", len(result.dropped))
    c[2].metric("Jobs fetched", sum(r.fetched for r in ran))
    c[3].metric("Companies with errors" if is_watch else "Sources with errors", sum(1 for r in ran if r.error))
    if is_watch:
        c[4].metric("New since last check", run.get("new", 0))
    st.caption(f"Ran {run['ran_at']:%Y-%m-%d %H:%M} · mode {opts.mode} · max {opts.max_years} yrs · "
               f"degree {opts.degree.upper()} · senior titles {'kept' if opts.allow_senior else 'dropped'}")
    if ran and all(r.error for r in ran):
        st.error("Every source failed. See the table below.")
    with st.expander("Companies" if is_watch else "Sources", expanded=any(r.error for r in ran)):
        st.dataframe(sources_frame(result.reports), hide_index=True, width="stretch")

    st.subheader(f"Matches ({len(result.kept)})")
    if result.kept:
        show_jobs(result.kept, f"{key}_kept")
    else:
        msg = "No postings passed every filter."
        if opts.mode == "strict":
            msg += (" That's normal in strict mode: few postings name DINOv3 and most are senior. "
                    "Try mode **dino**, or look at the near misses below.")
        st.info(msg)
    st.subheader(f"Filtered out ({len(result.dropped)})")
    st.caption("Postings that matched but failed a filter, with the reason.")
    show_jobs([d.job for d in result.dropped], f"{key}_dropped", [d.reason for d in result.dropped])

    csv_bytes, html_bytes = build_downloads(result, opts)
    stamp = run["ran_at"].strftime("%Y%m%d-%H%M")
    d = st.columns([1, 1, 3])
    d[0].download_button("Download CSV", csv_bytes, f"dino_jobs_{opts.mode}_{stamp}.csv", "text/csv",
                         key=f"{key}_dlcsv")
    d[1].download_button("Download HTML report", html_bytes, f"dino_jobs_{opts.mode}_{stamp}.html", "text/html",
                         key=f"{key}_dlhtml")
    if run.get("saved"):
        d[2].caption(f"Saved to {run['saved'][0].name} and {run['saved'][1].name} in results/")


# ---------- sidebar ----------

with st.sidebar:
    st.header("Job search")
    st.markdown("Two separate searches, each in its own tab:\n\n"
                "- **DINO search**: job boards, by keyword\n- **Company watch**: your target companies")
    with st.expander("API keys (optional, kept in memory for this session only)"):
        for var, label in KEY_VARS.items():
            val = st.text_input(label, type="password", key=f"key_{var}",
                                placeholder="set" if os.environ.get(var) else "")
            if val:
                os.environ[var] = val


# ---------- page ----------

st.title("Job search")
tab_dino, tab_watch, tab_rules, tab_boards, tab_past = st.tabs(
    ["DINO search", "Company watch", "Fit rules", "Boards", "Past runs"])

with tab_dino:
    st.caption("Job boards (Indeed, LinkedIn, Google for Jobs, JSearch, HN) searched by your keywords: DINOv3, "
               "vision language models, computational pathology, segmentation, whole-slide images, …")
    defaults = cli.build_parser().parse_args(["search"])  # same defaults as the CLI
    with st.expander("Search settings", expanded="dino_run" not in st.session_state):
        with st.form("search"):
            left, right = st.columns(2)
            with left:
                mode = st.radio("Mode", MODES, index=MODES.index(defaults.mode), horizontal=True,
                                help="broad = any one keyword · dino = DINOv3 or DINOv2/DINO · strict = DINOv3 only")
                min_score = st.number_input("Minimum score (broad mode)", 0, 200, defaults.min_score)
                active_now, skipped_now = cli.resolve_sources(list(cli.ALL_SOURCES))
                skip_reason = {r.name: r.skipped for r in skipped_now}
                sources = st.multiselect(
                    "Sources", cli.ALL_SOURCES, default=[s for s in cli.DEFAULT_SOURCES],
                    format_func=lambda s: s + (f"  (skipped: {skip_reason[s]})" if s in skip_reason else ""),
                    help="discover spends SerpApi credits and adds new boards to companies.txt.")
                with st.expander("Advanced"):
                    where = st.text_input("Where (keyword sources)", "United States")
                    hn_months = st.number_input("HN threads (months)", 1, 12, 1)
                    max_pages = st.number_input("Pages per query (SerpApi / JSearch)", 1, 10, 2)
                    results_wanted = st.number_input("JobSpy results per site and term", 10, 500, 50, step=10)
                    jobspy_sites = st.text_input("JobSpy sites", ",".join(jobspy_src.DEFAULT_SITES))
            with right:
                dino_filters = filter_controls("dino", defaults)
            run_dino = st.form_submit_button("Run search", type="primary", width="stretch")

    if run_dino:
        args = cli.build_parser().parse_args(["search"])  # start from the CLI defaults
        args.mode, args.min_score = mode, int(min_score)
        apply_filters(args, dino_filters)
        args.sources = sources or ["none-selected"]
        args.where, args.hn_months, args.max_pages = where, int(hn_months), int(max_pages)
        args.results_wanted, args.jobspy_sites = int(results_wanted), cli._csv_list(jobspy_sites)
        args.companies = str(COMPANIES)
        if not sources:
            st.error("Pick at least one source.")
        else:
            try:
                with st.spinner(f"Searching {', '.join(sources)}… (JobSpy and the LLM check can take minutes)"):
                    result, opts = cli.run_search(args)
            except cli.SetupError as exc:
                st.error(str(exc))
            else:
                save_run("dino", result, opts, dino_filters["save"])
    show_results("dino", "No DINO search yet this session. Open **Search settings** and press **Run search**.")

with tab_watch:
    st.caption(f"ML / CV / AI roles at the companies in `{WATCHLIST.name}`, with the same experience filters. "
               "Roles you haven't seen in an earlier check are marked NEW.")
    try:
        companies, wl_problems = watch.read_watchlist(WATCHLIST)
    except FileNotFoundError:
        companies, wl_problems = [], [f"{WATCHLIST.name} not found"]
    for p in wl_problems:
        st.warning(p)
    wdefaults = cli.build_parser().parse_args(["watch"])
    with st.expander("Watch settings", expanded="watch_run" not in st.session_state):
        with st.form("watch"):
            left, right = st.columns(2)
            with left:
                tier_names = {1: "Tier 1 (highest priority)", 2: "Tier 2", 3: "Lower priority"}
                tiers = st.multiselect("Company tiers", [1, 2, 3], default=[1, 2, 3],
                                       format_func=lambda t: tier_names.get(t, f"Tier {t}"))
                st.caption("Big employers (NVIDIA, J&J, Mayo, …) take up to a minute each; a full check takes "
                           "a few minutes. Companies read from *search* are found through Indeed.")
            with right:
                watch_filters = filter_controls("watch", wdefaults)
            run_watch = st.form_submit_button("Check companies", type="primary", width="stretch")
    with st.expander(f"Companies watched ({len(companies)})"):
        st.dataframe(pd.DataFrame([{"tier": c.tier, "company": c.name, "read from": c.kind,
                                    "careers page": c.careers_url} for c in companies]),
                     hide_index=True, width="stretch",
                     column_config={"careers page": st.column_config.LinkColumn("careers page")})
        st.caption(f"Edit `{WATCHLIST.name}` to add or remove companies.")

    if run_watch:
        args = cli.build_parser().parse_args(["watch"])
        apply_filters(args, watch_filters)
        args.watchlist, args.tiers = str(WATCHLIST), tiers or None
        try:
            with st.spinner("Checking companies… (a few minutes for the full list)"):
                result, opts, new = cli.run_watch(args)
        except cli.SetupError as exc:
            st.error(str(exc))
        else:
            save_run("watch", result, opts, watch_filters["save"], new=new)
    show_results("watch", "No company check yet this session. Open **Watch settings** and press **Check companies**.")

with tab_rules:
    st.markdown("Rules the **LLM fit check** applies to every match, on top of the built-in ones: accepts your "
                "degree (not PhD-only), at most the max years, and not senior (unless you keep senior titles). "
                "Write one rule per line in plain English, as something a good posting **satisfies**, "
                "e.g. `Does not require US citizenship or a security clearance.` Lines starting with # are ignored. "
                "A posting is dropped only when Claude quotes text that clearly breaks a rule.")
    current = FIT_RULES.read_text(encoding="utf-8") if FIT_RULES.exists() else ""
    with st.form("rules"):
        edited = st.text_area(FIT_RULES.name, current, height=300)
        if st.form_submit_button("Save rules"):
            FIT_RULES.write_text(edited, encoding="utf-8")
            st.success("Saved. The next search with the LLM fit check uses these rules.")

with tab_boards:
    st.markdown(f"Company boards scanned by the **ats** source, from `{COMPANIES.name}`.")
    try:
        boards, problems = read_companies(COMPANIES)
    except FileNotFoundError:
        boards, problems = [], [f"{COMPANIES.name} not found"]
    for p in problems:
        st.warning(p)
    checked = st.session_state.get("board_check", {})
    st.dataframe(pd.DataFrame([{
        "board": b.spec, "company": b.name,
        "jobs": checked[b.spec][1] if b.spec in checked and checked[b.spec][0] else None,
        "status": ("ok" if checked[b.spec][0] else f"error: {checked[b.spec][2]}") if b.spec in checked else "not checked",
    } for b in boards]), hide_index=True, width="stretch")
    if st.button("Check all boards", disabled=not boards):
        with st.spinner("Checking boards…"):
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=ats.MAX_WORKERS) as pool:
                st.session_state.board_check = dict(zip([b.spec for b in boards], pool.map(ats.check_board, boards)))
        st.rerun()

    st.markdown("**Add a board**")
    with st.form("add_board", clear_on_submit=True):
        url = st.text_input("Greenhouse, Lever or Ashby careers page or job link, or ats:slug",
                            placeholder="https://jobs.ashbyhq.com/company")
        label = st.text_input("Company name (optional)")
        if st.form_submit_button("Add"):
            try:
                board = parse_board(url, label)
            except ValueError as exc:
                st.error(str(exc))
            else:
                if append_company(COMPANIES, board):
                    st.success(f"Added {board.spec} ({board.name}). Press 'Check all boards' to confirm it responds.")
                else:
                    st.info(f"{board.spec} is already listed.")

with tab_past:
    files = sorted(RESULTS.glob("dino_jobs_*.csv"), reverse=True) if RESULTS.exists() else []
    if not files:
        st.info("No saved runs yet in results/.")
    else:
        pick = st.selectbox("Saved run", files, format_func=lambda p: p.stem.replace("dino_jobs_", ""))
        df = pd.read_csv(pick, encoding="utf-8-sig")
        status = st.radio("Show", ["kept", "dropped", "all"], horizontal=True)
        if status != "all" and "status" in df:
            df = df[df["status"] == status]
        df = filter_frame(df, st.text_input("Filter rows", key="past_q"))
        first = [c for c in ("url", "company_url", "posted") if c in df]
        last = [c for c in ("score", "tier") if c in df]
        df = df[first + [c for c in df.columns if c not in first + last] + last]
        st.dataframe(df, hide_index=True, width="stretch",
                     column_config={k: JOB_COLUMNS[k] for k in ("url", "company_url") if k in df})
        html_file = pick.with_suffix(".html")
        if html_file.exists():
            st.download_button("Download this run's HTML report", html_file.read_bytes(), html_file.name, "text/html")
