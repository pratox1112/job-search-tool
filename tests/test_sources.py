from datetime import datetime, timezone

import pytest

from dinojobs import http
from dinojobs.boards import Board, parse_board, read_companies
from dinojobs.sources import ats, hn, jobspy_src, jsearch, serpapi

from . import fixtures as fx

GH = Board("greenhouse", "acme", "Acme")
LV = Board("lever", "zoox", "Zoox")
AB = Board("ashby", "pano-ai", "Pano AI")


# ---------- Greenhouse ----------

def test_greenhouse(fake_api):
    calls = fake_api({"boards-api.greenhouse.io": fx.GREENHOUSE})
    jobs = ats.fetch_board(GH)
    assert calls[0][0] == "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
    assert calls[0][1] == {"content": "true"}
    j = jobs[0]
    assert (j.source, j.title, j.company, j.location) == (
        "greenhouse", "Machine Learning Engineer, Vision", "Acme Robotics", "Boston, MA")
    assert "We pretrain DINOv3 backbones." in j.description and "<" not in j.description
    assert "We're in Boston & remote." in j.description
    assert j.posted == datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)
    assert jobs[1].company == "Acme"  # falls back to the board label
    assert jobs[1].posted.date().isoformat() == "2026-11-20"


def test_greenhouse_bad_shape():
    with pytest.raises(http.HTTPError):
        ats.parse_greenhouse({"error": "nope"}, GH)


# ---------- Lever ----------

def test_lever(fake_api):
    calls = fake_api({"api.lever.co": fx.LEVER})
    jobs = ats.fetch_board(LV)
    assert calls[0][1] == {"mode": "json", "skip": 0, "limit": 100}
    j = jobs[0]
    assert j.title == "Computer Vision Scientist" and j.company == "Zoox"
    assert j.url == "https://jobs.lever.co/zoox/a1"
    assert j.location == "Foster City, CA / Boston, MA"
    assert "Qualifications:" in j.description and "PhD with 3+" in j.description
    assert "Equal opportunity" in j.description
    assert j.remote is False and jobs[1].remote is True
    assert j.posted == datetime(2025, 12, 1, tzinfo=timezone.utc)


def test_lever_paginates(fake_api, monkeypatch):
    monkeypatch.setattr(ats, "LEVER_PAGE", 2)
    page = [dict(fx.LEVER[1], id=str(i), text=f"Role {i}") for i in range(2)]
    calls = fake_api({"api.lever.co": lambda url, p: page if p["skip"] < 4 else page[:1]})
    assert len(ats.fetch_board(LV)) == 5
    assert [c[1]["skip"] for c in calls] == [0, 2, 4]


def test_lever_eu_host(fake_api):
    calls = fake_api({"api.eu.lever.co": []})
    ats.fetch_board(Board("lever_eu", "acme"))
    assert calls[0][0] == "https://api.eu.lever.co/v0/postings/acme"


# ---------- Ashby ----------

def test_ashby(fake_api):
    fake_api({"api.ashbyhq.com": fx.ASHBY})
    jobs = ats.fetch_board(AB)
    assert [j.title for j in jobs] == ["Founding ML Engineer", "Data Engineer"]  # unlisted skipped
    j = jobs[0]
    assert j.location == "San Francisco, CA / Remote - US / Boulder, CO"
    assert j.remote is False and jobs[1].remote is True
    assert j.description.startswith("Fine-tune DINOv3")
    assert jobs[1].description == "Build pipelines."  # HTML fallback
    assert j.posted.date().isoformat() == "2026-12-10"


# ---------- fetch_all / check ----------

def test_fetch_all_one_board_failing_is_a_warning(fake_api):
    fake_api({"boards-api.greenhouse.io": fx.GREENHOUSE, "api.lever.co": http.HTTPError("HTTP 500")})
    result = ats.fetch_all([GH, LV])
    assert len(result.jobs) == 2
    assert result.warnings == ["lever:zoox: HTTP 500"]


def test_fetch_all_every_board_failing_raises(fake_api):
    fake_api({})
    with pytest.raises(RuntimeError, match="all 2 boards failed"):
        ats.fetch_all([GH, LV])


def test_check_board(fake_api):
    fake_api({"api.ashbyhq.com": fx.ASHBY})
    assert ats.check_board(AB) == (True, 2, "")
    ok, n, err = ats.check_board(GH)
    assert not ok and "404" in err


def test_seed_companies_file_parses():
    boards, problems = read_companies("companies.txt")
    assert not problems and len(boards) == 7


# ---------- HN ----------

def test_hn(fake_api):
    calls = fake_api({"search_by_date": fx.HN_SEARCH, "items/46100000": fx.HN_ITEM})
    jobs = hn.fetch(months=1)
    assert calls[0][1]["tags"] == "story,author_whoishiring"
    assert len(jobs) == 2  # deleted comment skipped
    j = jobs[0]
    assert (j.company, j.title, j.location) == ("Lumen Bio", "ML Research Engineer", "Boston, MA or REMOTE")
    assert j.remote is True and j.url == "https://news.ycombinator.com/item?id=1"
    assert "DINOv3" in j.description
    assert jobs[1].title == "(see post)"


def test_hn_months_picks_only_hiring_threads():
    from unittest.mock import patch
    with patch.object(http, "get_json", return_value=fx.HN_SEARCH):
        assert [t for t, _ in hn.find_threads(2)] == ["46100000", "45800000"]


# ---------- SerpApi ----------

def test_discover_boards_parses_and_dedupes(fake_api):
    calls = fake_api({"serpapi.com": fx.SERP_DISCOVER})
    boards = serpapi.discover_boards(["DINOv3"], "KEY", max_pages=3)
    assert [b.spec for b in boards] == ["greenhouse:physicsx", "lever:zoox"]
    assert len(calls) == 1  # no "next" in pagination
    assert calls[0][1]["engine"] == "google" and '"DINOv3"' in calls[0][1]["q"]


def test_discover_appends_and_fetches(fake_api, tmp_path):
    f = tmp_path / "companies.txt"
    f.write_text("lever:zoox  # Zoox\n", encoding="utf-8")
    fake_api({"serpapi.com": fx.SERP_DISCOVER, "boards-api.greenhouse.io": fx.GREENHOUSE,
              "api.lever.co": fx.LEVER})
    result = serpapi.discover(["DINOv3"], "KEY", f)
    assert "greenhouse:physicsx" in result.warnings[0]
    assert [b.spec for b in read_companies(f)[0]] == ["lever:zoox", "greenhouse:physicsx"]
    assert len(result.jobs) == 4 and all("via discover" in j.flags for j in result.jobs)


def test_google_jobs(fake_api):
    pages = iter([fx.SERP_GOOGLE_JOBS, {"jobs_results": []}])
    calls = fake_api({"serpapi.com": lambda url, p: next(pages)})
    jobs = serpapi.google_jobs(["DINOv3"], "KEY", "United States", max_pages=5)
    assert len(calls) == 2 and calls[1][1]["next_page_token"] == "TOKEN2"
    j = jobs[0]
    assert (j.source, j.company, j.url) == ("google_jobs", "Orbital Eye", "https://www.linkedin.com/jobs/view/1")
    assert j.remote is True and "via LinkedIn" in j.flags and j.posted is not None
    assert jobs[1].url.startswith("https://www.google.com/") and jobs[1].remote is None


def test_serpapi_error_is_raised_and_empty_result_is_not(fake_api):
    fake_api({"serpapi.com": {"error": "Invalid API key."}})
    with pytest.raises(http.HTTPError, match="Invalid API key"):
        serpapi.google_jobs(["DINOv3"], "KEY", "US")
    fake_api({"serpapi.com": {"error": "Google hasn't returned any results for this query."}})
    assert serpapi.google_jobs(["DINOv3"], "KEY", "US") == []


def test_posted_from_ago():
    now = datetime(2026, 12, 16, tzinfo=timezone.utc)
    assert serpapi._posted_from_ago("3 days ago", now) == datetime(2026, 12, 13, tzinfo=timezone.utc)
    assert serpapi._posted_from_ago("Full-time", now) is None


# ---------- JSearch ----------

def test_jsearch(fake_api):
    calls = fake_api({"jsearch.p.rapidapi.com": fx.JSEARCH})
    jobs = jsearch.fetch(["DINOv3"], "KEY", "United States", days=7)
    url, params, headers = calls[0]
    assert params["query"] == "DINOv3 in United States" and params["date_posted"] == "week"
    assert headers["X-RapidAPI-Key"] == "KEY"
    j = jobs[0]
    assert (j.title, j.company, j.location) == ("Applied Scientist, Vision", "Pixel Labs", "Seattle, WA, US")
    assert j.remote is False and "via Indeed" in j.flags
    assert j.posted.date().isoformat() == "2026-12-08"


def test_jsearch_bad_shape():
    with pytest.raises(http.HTTPError):
        jsearch.parse({"message": "You are not subscribed to this API."})


# ---------- JobSpy ----------

def test_jobspy_rows_to_jobs():
    jobs = jobspy_src.rows_to_jobs(fx.JOBSPY_ROWS)
    assert len(jobs) == 1  # NaN title skipped
    j = jobs[0]
    assert (j.source, j.company, j.url) == ("jobspy", "Orbital Eye", "https://www.linkedin.com/jobs/view/1")
    assert j.remote is True and "via linkedin" in j.flags
    assert j.posted == datetime(2026, 12, 12, tzinfo=timezone.utc)


def test_http_errors_redact_keys():
    assert "SECRET" not in http._redact("https://serpapi.com/search.json?q=x&api_key=SECRET&n=1")


def test_parse_board_from_discovered_link():
    assert parse_board("https://jobs.lever.co/zoox/abc-123").spec == "lever:zoox"


# ---------- JobSpy fetch (fake scrape_jobs; never scrapes in tests) ----------

class _FakeFrame:
    def __init__(self, rows):
        self.rows = rows

    def __len__(self):
        return len(self.rows)

    def to_dict(self, orient):
        assert orient == "records"
        return self.rows


def _install_fake_jobspy(monkeypatch, behaviour):
    import logging
    import sys
    import types

    calls = []

    def scrape_jobs(site_name=None, search_term=None, google_search_term=None, location=None,
                    results_wanted=None, hours_old=None, country_indeed=None, verbose=None,
                    fetch_description=None):
        site = site_name[0]
        calls.append((site, search_term, hours_old))
        result = behaviour(site, search_term)
        if isinstance(result, str):  # simulate JobSpy logging a failure and returning nothing
            logging.getLogger(f"jobspy.{site}").error(result)
            return _FakeFrame([])
        return _FakeFrame(result)

    monkeypatch.setitem(sys.modules, "jobspy", types.SimpleNamespace(scrape_jobs=scrape_jobs))
    return calls


def test_jobspy_fetch_reports_each_site(monkeypatch):
    row = dict(fx.JOBSPY_ROWS[0], site="indeed")
    calls = _install_fake_jobspy(monkeypatch, lambda site, term:
                                 [row] if site == "indeed" else "response status code 429 (blocked: use a proxy)")
    result = jobspy_src.fetch(["DINOv3", "image segmentation"], "United States",
                              sites=["indeed", "linkedin"], days=7)
    assert len(result.jobs) == 2
    assert result.warnings[0] == "jobs per site: indeed 2, linkedin 0"
    assert "linkedin: blocked, rate-limited by IP (HTTP 429)" in result.warnings[1]
    # multi-word terms are quoted; linkedin stops after the first 429; 7 days -> 168 hours
    assert calls == [("indeed", "DINOv3", 168), ("indeed", '"image segmentation"', 168),
                     ("linkedin", "DINOv3", 168)]


def test_jobspy_fetch_all_sites_failing_raises(monkeypatch):
    _install_fake_jobspy(monkeypatch, lambda site, term: "response status code 307")
    with pytest.raises(RuntimeError, match="zip_recruiter: blocked"):
        jobspy_src.fetch(["DINOv3"], "United States", sites=["zip_recruiter"])


def test_jobspy_marks_missing_descriptions(monkeypatch):
    row = dict(fx.JOBSPY_ROWS[0], site="glassdoor", description=None)
    _install_fake_jobspy(monkeypatch, lambda site, term: [row])
    result = jobspy_src.fetch(["DINOv3"], "United States", sites=["glassdoor"])
    assert "no description from site" in result.jobs[0].flags
    assert any("without descriptions" in w for w in result.warnings)


# ---------- JSearch v5 (real response, captured 2026-12-16, trimmed to 2 jobs) ----------

def _live(name):
    import json
    from pathlib import Path
    return json.loads((Path(__file__).parent / "live_fixtures" / name).read_text(encoding="utf-8"))


def test_jsearch_v5_real_response():
    jobs = jsearch.parse(_live("jsearch_v5_search.json"))
    assert len(jobs) == 2
    merck, mda = jobs
    assert merck.title.startswith("Associate Scientist, Post Doc Fellow- Computational Pathology")
    assert merck.company == "Merck" and merck.location == "Massachusetts"  # no city: falls back to job_location
    assert merck.url.startswith("https://jobs.merck.com/")
    assert merck.remote is False and merck.posted.date().isoformat() == "2026-12-13"
    assert "Computational Pathology" in merck.description
    assert mda.company == "MD Anderson" and mda.location == "Houston, TX"


def test_jsearch_v5_endpoint_and_cursor_paging(fake_api):
    page1 = _live("jsearch_v5_search.json")
    page2 = {"status": "OK", "data": {"jobs": page1["data"]["jobs"][:1], "cursor": None}}
    pages = iter([page1, page2])
    calls = fake_api({"jsearch.p.rapidapi.com/search-v2": lambda url, p: next(pages)})
    jobs = jsearch.fetch(["computational pathology"], "KEY", "United States", pages=5)
    assert len(jobs) == 3
    assert [c[0] for c in calls] == [jsearch.URL] * 2 and jsearch.URL.endswith("/search-v2")
    assert "cursor" not in calls[0][1] and calls[1][1]["cursor"] == page1["data"]["cursor"]
