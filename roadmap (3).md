# roadmap.md: dino-job-search

Read this before changing anything in the repo.

## TL;DR

`dino-job-search` is a Python command-line tool that the owner runs **by hand, whenever he wants**. It searches
job postings and returns roles that:

1. **mention DINOv3**, and
2. **require 3 years of experience or less**, read for someone with a **master's degree**.

v1 is written and passes 304 offline tests. On 2026-12-16 the `ats` and `hn` sources ran against the live APIs
(all 7 boards responded; see Current status). `jobspy`, `gjobs`, `jsearch` and `discover` have **not** run live yet.
Your first job is to finish Phase 0, not to add features.

## Who it's for and why

- **Owner:** Pratosh, MS in Electrical and Computer Engineering (Computer Vision / ML) at Northeastern, graduating Dec 2026.
- **His edge:** hands-on DINOv3 pretraining during a computational pathology internship at Mayo Clinic, working from
  a clone of Meta's DINOv3 repo on whole-slide-image tiles. That is why pathology foundation-model terms are in the
  keyword list and why `--degree ms` is the default.
- **Goal:** find postings that explicitly ask for that skill and that don't screen him out for seniority.
- **Reality check:** few postings name DINOv3, and most that do are senior. Zoox wants 6+ years with an MS
  (3+ with a PhD), Pano AI wants 5+, and PhysicsX and Artera use Senior/Staff titles. When the default
  `strict` mode returns nothing, the tool is **working correctly**, not broken. `--mode dino` and
  `--show-dropped` exist for exactly this case.

## Scope

**In scope:** an on-demand CLI, read-only fetching from public job sources, filtering and ranking, terminal + CSV + HTML
output, and maintaining `companies.txt`.

**Out of scope. Do not build these unless he explicitly asks:**
- alerts or notifications of any kind (email, Telegram, Slack, push)
- cron jobs, GitHub Actions schedules, background daemons, watchers
- a database of seen jobs
- auto-applying, form filling, or anything that logs into job sites
- a web app or hosted service

He specifically rejected an alert system. The tool runs when he runs it, and only then.

**Exception he asked for (2026-12-16):** a local Streamlit page, `app.py` (`streamlit run app.py`). It runs a
search only when he presses "Run search", calls the same `cli.run_search()` as the CLI, and also shows the boards
in `companies.txt` (check/add) and past runs saved in `results/`. It is not hosted, scheduled or always-on;
keep it that way. Streamlit is optional: the CLI and core package never import it.

## How to run

```bash
python -m venv .venv && .venv/Scripts/activate   # Windows; on macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q                         # expect 304 passed (the app test is skipped without streamlit)
python -m dinojobs check                    # does every board in companies.txt respond?
python -m dinojobs                          # = search: broad keywords, last 7 days, <=3 yrs, MS rules
python -m dinojobs --mode dino --show-dropped
python -m dinojobs add <careers or job URL> # add a Greenhouse/Lever/Ashby board
streamlit run app.py                        # local page: run searches and browse results
```

Environment variables (all optional; sources without a key or package are skipped and listed as skipped):

| Variable | Enables |
|---|---|
| `SERPAPI_API_KEY` (or `SERPAPI_KEY`) | `discover` and `gjobs` sources |
| `RAPIDAPI_KEY` (or `JSEARCH_API_KEY`) | `jsearch` source |
| `CLAUDE_CODE_PATH` | where `claude.exe` is, if it isn't on PATH or in the VS Code extension (used by `--llm`) |

`python-jobspy` installed enables the `jobspy` source (LinkedIn + Indeed by default).

Default sources: `jobspy, gjobs, jsearch, hn` (those without a key or package show as skipped). The owner wants
a search over all employers, not a fixed company list (2026-12-16), so the company-board source `ats` is opt-in
(`--sources ats,...` or `all`). `discover` also runs only when asked for, because it spends SerpApi credits
and appends boards to `companies.txt`.

JobSpy sites default to `indeed,linkedin`. Live check 2026-12-16 (python-jobspy 1.5.0): Indeed works with full
descriptions; LinkedIn works until it rate-limits the IP (HTTP 429); Glassdoor returns no descriptions; JobSpy's
Google scraper returned nothing; ZipRecruiter was blocked (HTTP 307). JobSpy logs failures instead of raising,
so `jobspy_src.fetch` runs each site on its own, captures those logs, and reports them as warnings (with a
per-site count); after a 429 it stops querying that site. Multi-word terms are sent as quoted phrases.

The "Sources" table shows per source: `fetched` (jobs returned), `matched` (passed the keyword step),
`kept` (passed every filter, after dedupe), time, and any error or per-board warnings.

## Architecture

```
sources ──► list[Job] ──► evaluate() per job ──► dedupe() ──► optional LLM refine ──► sort ──► output
                           1. keyword tiers (--mode)
                           2. --exclude-title words
                           3. parse required years (for --degree)
                           4. senior-title check (dropped unless --allow-senior)
                           5. years > --max-years → dropped; not stated → kept + flagged
                           6. --location / --remote
                           7. --days (only when a post date is known)
```

Each source is a zero-argument "fetcher" passed to `pipeline.run()`. If a fetcher raises, the error is recorded
in its `SourceReport` and the run continues. One broken source must never kill a search.

### Module map

| Path | What it does |
|---|---|
| `dinojobs/cli.py` | argparse CLI: `search` (default), `add`, `check`. Resolves which sources are active. |
| `dinojobs/models.py` | `Job` dataclass, the one normalized record every source produces. |
| `dinojobs/match.py` | Keyword tiers (`TERMS`), plain-"DINO" handling, `score_text()`, `passes(mode)`, `search_terms_for(mode)`. |
| `dinojobs/experience.py` | `required_years(text, degree)`, `find_mentions()`, `is_senior_title()`. |
| `dinojobs/pipeline.py` | `Options`, `evaluate()`, `dedupe()`, `run()`, `SourceReport`, `Dropped`, `Result`. |
| `dinojobs/boards.py` | Parses board URLs / `ats:slug` specs; reads and appends `companies.txt`. |
| `dinojobs/http.py` | Shared `requests` session with retries/backoff, `get_json()`, `HTTPError`. |
| `dinojobs/text.py` | `html_to_text()` (unescapes first, since Greenhouse sends escaped HTML), `norm_key()`. |
| `dinojobs/output.py` | Rich terminal tables, CSV, and a light/dark HTML report including a "filtered out" section. |
| `dinojobs/llm.py` | Optional LLM fit check: runs Claude Code headless (`claude -p`, structured JSON, no tools) on each kept job; `decide()` turns its answer into fit / unclear / reject. |
| `dinojobs/sources/ats.py` | Greenhouse, Lever (US + EU), Ashby public board APIs; parallel `fetch_all()` (8 threads). |
| `dinojobs/sources/hn.py` | HN "Ask HN: Who is hiring?" threads via the Algolia HN API. |
| `dinojobs/sources/serpapi.py` | `discover()`: Google search over ATS domains to find new boards. `google_jobs()`: Google for Jobs. |
| `dinojobs/sources/jsearch.py` | JSearch on RapidAPI. |
| `dinojobs/sources/jobspy_src.py` | JobSpy wrapper (LinkedIn / Indeed / Glassdoor / Google). |
| `companies.txt` | Boards to scan. `ats:slug  # Label` per line. `discover` appends new ones here. |
| `tests/fixtures.py` | Synthetic API payloads shaped like each provider's documented response. |
| `tests/test_*.py` | Experience parser, keyword tiers, board parsing, each source parser, pipeline, CLI end to end. |

## Behavior that must not change without asking

- **Defaults:** `--mode broad`, `--days 7`, `--max-years 3`, `--degree ms`, senior titles dropped, unknown experience
  **kept and flagged**. (Owner changed these on 2026-12-16 from `strict` / no date limit: he always wants a broad
  search where any one of his terms is enough, limited to the past week. `--days 0` means any age. The
  `pipeline.Options` dataclass keeps neutral library defaults; the CLI and the Streamlit page use the parser's.)
- **Keyword tiers** (`match.py`):
  - Tier 1: `DINOv3` (also "DINO v3", "dino-v3", any case), weight 100.
  - Tier 2: `DINOv2` (40); plain `DINO` (case-sensitive, 40, or 10 if DINOv2 already matched).
  - Tier 3: self-supervised, vision language model (VLM, case-sensitive acronym), image segmentation (image /
    semantic / instance / panoptic / medical image / cell / nuclei / tissue / gland), iBOT, JEPA, masked image
    modeling / MAE-as-autoencoder, vision foundation model, ViT, contrastive learning, representation learning.
    Grounding DINO / DINO-DETR land here at weight 3.
  - Tier 4: computational/digital pathology, whole-slide images / WSI, pathology FMs (UNI, Virchow, CONCH, Phikon,
    H-optimus, GigaPath).
  - Weight 10, enough alone for `broad`: self-supervised, vision language model, image segmentation, computational
    pathology, digital pathology, whole-slide images, pathology foundation model. Others are 3–8 and need a partner.
  - Added from the owner's resume (2026-12-16). Weight 10: foundation model, multiple instance learning (also CLAM,
    attention-based MIL), histopathology, OpenSlide, medical imaging, CT / DICOM (DICOM, computed tomography,
    intracranial hemorrhage, or "CT" only before scan/imaging/data/volume, because bare "CT" is Connecticut).
    Weight 5: linear probing, distributed training (multi-GPU, multi-node), oncology / cancer.
  - `broad` queries for keyword sources: DINOv3, vision language model, computational pathology, image segmentation,
    whole slide images, histopathology, medical imaging, foundation model (one request per term per page).
  - Tiers 3 + 4 together are capped at 30 points, so buzzwords can't outrank a real DINO mention.
  - Modes: `strict` = tier 1; `dino` = tier 1 or 2; `broad` = any tier with score ≥ `--min-score` (default 10).
- **Experience rules** (`experience.py`, each one has a test):
  - Only numbers within ~50 characters before or ~90 after the word "experience" count.
  - Ranges use the minimum ("3-5 years" → 3). Word numbers work ("Two (2) years" → 2).
  - Degree-specific numbers for a degree he doesn't hold are skipped: "MS or PhD with 6+ years (PhD with 3+)" → 6 for MS, 3 for PhD.
  - Degree alternatives take the easiest qualifying path: "BS + 5 years, or MS + 3 years" → 3.
  - Requirements with no degree attached stack: "2+ years Python, 4+ years ML" → 4.
  - Numbers under Preferred / Nice-to-have headings, or followed by "is a plus", only count if nothing is required.
  - "founded 10 years ago" isn't experience. "10 ms latency" isn't a Master's (short degree tokens are case-sensitive).
- **Dedupe:** key = normalized company + normalized title. Kept copy priority: greenhouse > lever > ashby > hn >
  jsearch > google_jobs > jobspy, then the longer description. Other copies are noted as `also on <source>`.
- **Ranking:** best tier first, then score (descending), then fewest required years.
- **Outputs:** `results/dino_jobs_<mode>_<YYYYMMDD-HHMM>.csv` and `.html`, unless `--no-files` is passed.

## Current status

**Done (offline-tested):**
- All modules above; 304 tests passing. `tests/conftest.py` makes any un-mocked `get_json` call fail, so tests
  can't reach the network by accident.
- `companies.txt` seeded with 7 boards that had DINOv3 or DINOv2 postings in Dec 2026:
  `greenhouse:physicsx`, `ashby:boon`, `ashby:pano-ai`, `lever:artera`, `lever:zoox`, `greenhouse:detect94`,
  `greenhouse:darkwolfsolutions`. Those specific postings may have closed since.

**Live run, 2026-12-16 (Phase 0 steps 2-3, partial):**
- `check`: 7/7 boards responded (PhysicsX 42 jobs, Boon 0, Pano AI 4, Artera 6, Zoox 266, Detect94 1, Dark Wolf 38).
- `--mode dino`: ats fetched 357, hn fetched 234; 0 kept. The two DINOv3 postings were correctly dropped:
  Zoox "ML Engineer - Vision Foundation Models" (6+ yrs with MS, PhD with 3+) and Artera "Senior/Staff ML
  Scientist, Computational Pathology" (senior title, 5+ yrs). Both figures were checked against the posting text.
- PhysicsX job links live on `job-boards.eu.greenhouse.io`, but `boards-api.greenhouse.io` serves the board;
  `add` accepts EU Greenhouse URLs.
- Default search (broad, 7 days, jobspy + hn): jobspy fetched 54 (indeed 44, linkedin 10 before a 429),
  15 kept, 25 near misses; hn 234 fetched, 0 kept.
- With keys set and the resume keywords: jobspy 158 fetched (indeed; linkedin 429), gjobs 85 fetched / 33 kept, 121 kept in total. jsearch returned 404 (`/search` gone in API v5); fixed to `/search-v2` with cursor paging, then verified live (1 request, 7 jobs from the last week).
- Still to do: run `discover` live; spot-check 5 kept results (step 4); dedupe misses "Merck" vs "Merck & Co., Inc." (Phase 3).

**Not verified. Check these against real responses:**

| Source | Fields the parser depends on |
|---|---|
| Greenhouse `GET boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true` | `jobs[].title, absolute_url, content` (entity-escaped HTML), `location.name`, `company_name`, `first_published` / `updated_at` |
| Lever `GET api.lever.co/v0/postings/{slug}?mode=json&skip&limit` | `text, hostedUrl, descriptionPlain, lists[].text/content, additionalPlain, categories.location/allLocations, createdAt` (ms epoch), `workplaceType` |
| Ashby `GET api.ashbyhq.com/posting-api/job-board/{slug}` | `jobs[].title, jobUrl, descriptionPlain / descriptionHtml, location, secondaryLocations[].location` (shape uncertain), `isRemote, isListed, publishedAt` |
| HN Algolia `search_by_date?tags=story,author_whoishiring`, `items/{id}` | `hits[].title, objectID`; `children[].text, id, created_at, author` |
| SerpApi `engine=google` / `engine=google_jobs` | `organic_results[].link/title`, `serpapi_pagination.next / next_page_token`, `jobs_results[].title, company_name, description, location, via, apply_options[].link, detected_extensions.work_from_home` |
| JSearch v5 `GET jsearch.p.rapidapi.com/search-v2` ✅ verified live 2026-12-16 | `data.jobs[].job_title, employer_name, job_publisher, job_apply_link, job_description, job_location (or job_city/state/country), job_is_remote, job_posted_at_datetime_utc`; paging via `data.cursor` → `cursor` param. The old `/search` endpoint returns 404. Real trimmed response: `tests/live_fixtures/jsearch_v5_search.json` |
| JobSpy `scrape_jobs()` | DataFrame columns `site, title, company, location, job_url, job_url_direct, description, date_posted, is_remote` (checked against python-jobspy 1.5.0) |

### LLM fit check (owner request, 2026-12-17)

The owner asked for a second layer where an LLM reads each posting and judges whether it fits him, using
**Claude Code** (his login, no API key). Built and run live on 6 real postings on 2026-12-17 with `opus`.
- `--llm [opus|sonnet|haiku]` (bare `--llm` = opus), `--llm-max 40`, `--fit-rules fit_rules.txt`. On the page:
  the "LLM fit check" checkbox in the sidebar and the **Fit rules** tab.
- Built-in checks: accepts an MS (not PhD-only), ≤ `--max-years` for an MS, not senior (unless `--allow-senior`).
- Extra checks: plain-English lines in `fit_rules.txt`. Turned on by the owner on 2026-12-17: **drop internships
  (incl. co-ops and part-time student roles)** and **drop roles requiring a security clearance / US citizenship /
  green card**. The other examples stay commented out; don't turn them on without asking.
- Free title filter, always on (2026-12-17): `experience.student_or_phd_title()` drops intern / co-op / student
  researcher / student worker, postdoc, and PhD-only titles ("PhD" with no MS/BS alternative in the title) before the
  LLM runs. Opt out: `--allow-student-roles` or the page checkbox. On the 2026-12-17 01:31 run it caught 15 of 119
  kept jobs. PhD-only requirements stated only in the body are left to the LLM check.
- A posting that never mentions a rule's topic **passes** that rule (prompt `fit-2`); "unclear" is only for
  ambiguous mentions. With `fit-1`, silence counted as unclear and almost every job came back unclear.
- The model reports facts per job; `llm.decide()` makes the call. Drop only on: degree "no", years > max, senior,
  or a rule "fail" (with a quote). "Unclear" keeps the job and flags it. Errors keep the job and flag it.
- Each job gets a `fit` value (fit / unclear / reject / error / not checked), shown in the CSV, page and notes.
- Answers are cached in `.cache/llm/`, keyed by prompt version + model + rules + posting text.
  Bump `PROMPT_VERSION` when the prompt or schema changes.
- Not yet measured for accuracy. Compare it against the rules in Phase 1.
- The old Pydantic AI `--llm provider:model` path was removed; it had never run live.

### Two links per job (owner request, 2026-12-17)

- `Job.url` = where the job was found; `Job.company_url` = the employer's own posting, or "" if no source gave one.
- `dinojobs/links.py` labels links as job board vs employer (`AGGREGATORS` list; any other domain, including
  Workday / Greenhouse / iCIMS / Taleo pages, counts as the employer) and unwraps tracking redirects
  (e.g. recruitics `rx_url`).
- Sources: JobSpy `job_url_direct`; Google Jobs `apply_options`; JSearch `job_apply_link` plus `apply_options`;
  ats boards are their own company link; HN has none. Dedupe copies a company link over from a duplicate.
- Column order on the page, CSV and HTML: found-on link, company page, posted, … , score, tier.
- Live check (Indeed, 1 term): 3 of 3 jobs had a company link (Taleo, plus 2 recruitics redirects to Workday).
  Coverage on the other sources hasn't been measured yet.

### Company watch: the second search (owner request, 2026-12-17)

The owner wants two separate searches: the DINO search (job boards by keyword) and a **company watch** over his
target companies in `watchlist.txt` (`tier | company | board | careers page`; 36 entries, Roche + Genentech share
one Workday board). The owner approved building the Workday reader.
- Command line: `python -m dinojobs watch [--tiers 1,2] [--llm]`. On the page: the **Company watch** tab.
- Readers in `dinojobs/sources/careers.py`: Workday (15 companies), Oracle Recruiting Cloud (Mayo `Mayo-US`,
  Stanford `CX_1`), Eightfold (Microsoft), BambooHR (Proscia, Indica Labs), Recruitee (DeepHealth). Also existing
  Greenhouse (PathAI, Aidoc = `aidocmedical`), Lever (Artera) and Ashby (Pathos, Rad AI, Owkin).
  `search` (Broad, Viz.ai, Google, Ibex, Nucleai, Aiforia, Visiopharm, Hologic, ORNL) = JobSpy Indeed query filtered
  to the company name, because their job systems couldn't be read. On the first run Aiforia, Ibex, Nucleai, Visiopharm
  and ORNL returned 0 jobs this way.
- Workday rate-limits bare API calls (HTTP 429). It works after opening the careers page in the same session with
  browser headers; 3 companies at a time, 0.4 s between calls, backoff on 429 and on connection errors.
- Keyword-search systems are queried with `careers.WATCH_QUERIES`; only plausible titles get their full text
  fetched, at most 40 per company.
- Filter: `--mode watch` = an ML/CV/AI title (`watch.ROLE_TITLE_RE`), or a technical title whose posting matches
  the DINO keywords; then the same years / senior / intern-PhD-faculty / LLM checks. `--days` defaults to 0 (all
  open roles).
- NEW: `.cache/watch_seen.json` remembers every kept role; roles not seen before are NEW. The first check only
  sets the baseline. Sorted NEW first, then by company tier.
- First full live run (2026-12-17): 36 companies in ~5 min, 82 roles kept. Fixed afterwards: clinical "imaging"
  titles (MRI tech, imaging operations) no longer count; faculty / professor titles are dropped; transient
  connection errors and timeouts are retried (Merck, Philips and Stanford had failed once).

### US jobs only (owner request, 2026-12-18)

- `Options.us_only` (default on, both searches). `dinojobs/geo.py: is_us_location()` returns True / False / None;
  only False (clearly outside the US) is dropped, with the reason "outside the US: <location>". Empty, "Remote" and
  bare US city names are None and stay. A multi-location job counts as US if any location is in the US.
- Workday jobs get their country appended to the location ("HEL AA (Finland)"), because Workday often gives only
  an internal site code.
- Opt out: `--anywhere`, or untick "United States only" on the page.
- Checked against the locations in the last 4 saved runs (1,061 rows): 595 US, 233 clearly foreign (Tel Aviv,
  Hyderabad, Barcelona, Basel, ...), 233 undecided (mostly bare US cities such as Boston and Chicago, plus site codes
  that the Workday country now resolves).

## Roadmap

### Phase 0: Make it work on live data (do this first)

1. Install the requirements and run `python -m pytest -q`. Confirm all tests pass before touching anything.
2. Run `python -m dinojobs check`. For any board that fails, find out why (renamed slug, moved ATS, board closed).
   Fix the slug if you can. **Ask before deleting** a board from `companies.txt`.
3. Run each source on its own and read the "Sources" table:
   `--sources ats`, `--sources hn`, `--sources jobspy`, and, if keys are set, `gjobs`, `jsearch`, `discover`.
   For each, confirm that `fetched` > 0 and that descriptions are non-empty, readable text.
4. Spot-check 5 results against the real posting pages: title, company, location, and the years figure.
5. When a parser is wrong, capture a real response, trim it to 2–3 jobs, save it as a JSON fixture, write a test
   that fails, then fix the parser. Keep the synthetic fixtures for edge cases.
6. Reconcile this document with the code. If something here doesn't match the repo, the code wins: update this file.

**Done when:** every available source reports `fetched` > 0 with no error, and the spot-checked results match the
real pages.

### Phase 1: Measure accuracy on real postings

1. Collect ~50 real postings (a mix of kept and filtered-out matches) into `tests/eval/labeled.jsonl`: description
   text plus labels for minimum years (MS track), senior yes/no, and DINOv3 mention type.
2. **The owner confirms the labels.** Don't label silently and call it ground truth.
3. Add an eval script that reports the accuracy of `required_years()` and `is_senior_title()` and lists the mismatches.
4. Fix the most common failure patterns, with one test per fix.
5. Optionally compare `--llm` against the regex on the same set.

**Done when:** accuracy numbers are **measured and reported**, and every fix has a test. Never put an estimated
number in the README.

### Phase 2: Wider coverage

1. Grow `companies.txt`: run `discover` with DINOv3 and DINOv2 terms, and add boards by sector (computational pathology,
   medical imaging, robotics and self-driving perception, geospatial / earth observation, computer-vision startups).
2. Candidate new ATS sources, each needing `parse_board` support, a parser, a fixture test and `add` support:
   Workable, SmartRecruiters, Recruitee, Personio.
3. Workday powers many large companies but has no official public API, and its careers-site JSON endpoint is fragile.
   **Ask before building it.**

**Done when:** each new source passes the same checks as Phase 0.

### Phase 3: Quality of life (still on-demand only)

- **Better dedupe:** strip company suffixes (Inc, LLC, Ltd, Corp) and use a fuzzy title match. The existing test that
  expects "Acme Robotics, Inc" and "Acme Robotics" to stay separate must be updated deliberately, not deleted.
- **Optional local response cache** (e.g. `.cache/` with a TTL of a few hours, plus `--refresh`), so re-running with
  different filters doesn't refetch everything.
- **Salary column** when the source provides one (Ashby `includeCompensation`, JSearch, JobSpy).
- **Optional "new since last run" marker**, computed only when he runs the tool and off by default. Ask before
  adding it; it must not turn into an alert.

### Phase 4: Polish

- `pyproject.toml` with a `dinojobs` console script.
- Clean README with the measured Phase 1 accuracy, so the project can also go on his portfolio.

## Working rules for Claude Code

- Run `python -m pytest -q` before and after every change. Everything must pass.
- Every parser or regex change gets a test that fails before the fix and passes after.
- Tests stay offline: monkeypatch `dinojobs.http.get_json`. Never call SerpApi or JSearch in tests, because they cost
  money per request.
- A source failure is recorded in its `SourceReport` and shown in the "Sources" table. It never crashes the run.
- No API keys in code or committed files; environment variables only. Keep `results/` and any cache out of git
  (add a `.gitignore` if one is missing).
- Core dependencies stay `requests` + `rich`. Optional packages (`python-jobspy`, `streamlit`) are imported
  lazily inside the functions that use them.
- Be polite to public endpoints: keep the 8-thread cap and backoff retries. Don't add aggressive or logged-in scraping.
- Report problems plainly. If a source returns 0 jobs or a live check fails, say so and show the error; don't hide
  it behind a silent fallback.
- Never invent numbers (accuracy, counts, coverage) in code output, docs or commit messages.
- **Ask first before:** changing defaults, deleting boards, adding any out-of-scope feature, or adding a source that
  needs a login.

## Known limitations

- Plain "DINO" is case-sensitive, so "Dino" (a name) doesn't match. "Grounding DINO" and "DINO-DETR" are detectors
  and don't count as DINO.
- "UNI" is matched case-sensitively so "university" doesn't hit. "MAE" alone isn't matched (it often means
  mean absolute error), and "SSL" isn't matched (TLS).
- The senior-title regex includes "lead" and "architect", which can occasionally drop a junior role with an odd title.
- With `--location`, jobs with an unknown location and remote jobs are always kept.
- `--days` only filters jobs whose post date is known.
- HN company, title and location are guessed from the first line's `Company | Role | Location` format.
- JobSpy is scraping: LinkedIn rate-limits per IP, each search tops out around 1,000 results, and
  `linkedin_fetch_description=True` makes it slow.
- Dedupe only merges exact normalized company + title matches (see Phase 3).

## Open questions for the owner

1. Which locations matter most? The default `--where` is "United States".
2. Should Workday-based large companies be covered, given how fragile that source is?
3. Is a salary column worth adding?
