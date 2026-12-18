"""Company watch, offline: careers-site parsers on real captured responses, a fake HTTP client, watchlist."""

import copy
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from dinojobs import cli, watch
from dinojobs.match import score_text
from dinojobs.models import FetchResult, Job
from dinojobs.pipeline import Options, evaluate
from dinojobs.sources import careers

FX = json.loads((Path(__file__).parent / "live_fixtures" / "watch_sources.json").read_text(encoding="utf-8"))
NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)


# ---------- parsers on real responses ----------

def test_workday_detail():
    j = careers.parse_workday_detail(FX["workday_detail"], "Tempus AI", "https://tempus.wd5.myworkdayjobs.com",
                                     "Tempus_Careers")
    assert j.source == "workday" and j.title == "(Staff) Senior Machine Learning Engineer"
    assert j.location.startswith("Chicago / Redwood City") and j.remote is True
    assert j.url.startswith("https://tempus.wd5.myworkdayjobs.com/") and j.company_url == j.url
    assert j.posted.date() == date(2026, 12, 9) and "precision medicine" in j.description


@pytest.mark.parametrize("text, days", [("Posted Today", 0), ("Posted Yesterday", 1),
                                        ("Posted 8 Days Ago", 8), ("Posted 30+ Days Ago", 30)])
def test_workday_posted_on(text, days):
    assert (NOW - careers._ago(text, NOW)).days == days


def test_oracle():
    req = FX["oracle_list"]["items"][0]["requisitionList"][0]
    j = careers.parse_oracle(req, FX["oracle_detail"]["items"][0], "Stanford", "careersearch.stanford.edu", "CX_1")
    assert (j.source, j.title, j.location) == ("oracle", "Treasurer", "Redwood City, CA, United States")
    assert j.url == "https://careersearch.stanford.edu/hcmUI/CandidateExperience/en/sites/CX_1/job/202129"
    assert "Stanford University" in j.description and j.posted.date() == date(2026, 12, 17)


def test_eightfold():
    pos = FX["eightfold_list"]["data"]["positions"][0]
    j = careers.parse_eightfold(pos, FX["eightfold_detail"]["data"], "Microsoft", "apply.careers.microsoft.com")
    assert j.title.startswith("Research Intern - Machine Learning") and j.location == "Redmond, WA, US"
    assert j.url.startswith("https://") and "Research Internships at Microsoft" in j.description and j.posted


def test_bamboohr():
    item = FX["bamboo_list"]["result"][0]
    j = careers.parse_bamboohr(FX["bamboo_detail"]["result"]["jobOpening"], "Proscia",
                               "https://proscia.bamboohr.com/careers", item)
    assert (j.title, j.location) == ("Senior Software Engineer", "Philadelphia, Pennsylvania, United States")
    assert j.url == "https://Proscia.bamboohr.com/careers/271" and "Proscia" in j.description
    assert j.posted.date() == date(2026, 8, 19)


def test_recruitee():
    (j, _) = careers.parse_recruitee(FX["recruitee"], "DeepHealth")
    assert (j.title, j.company, j.remote) == ("Healthcare Migration Engineer", "DeepHealth", True)
    assert j.location == "Somerville, Massachusetts, United States" and "5+ years" in j.description
    assert j.posted == datetime(2026, 12, 11, 17, 43, 29, tzinfo=timezone.utc)


# ---------- fetchers with a fake client ----------

class FakeClient:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def visit(self, url):
        self.calls.append(("visit", url))

    def _route(self, url, params):
        self.calls.append(("call", url, params))
        for key, value in self.routes.items():
            if key in url:
                return value(url, params) if callable(value) else copy.deepcopy(value)
        raise AssertionError(f"unexpected URL {url}")

    def get_json(self, url, params=None, headers=None):
        return self._route(url, params)

    def post_json(self, url, body, headers=None):
        return self._route(url, body)


def test_fetch_workday_searches_filters_titles_and_fetches_details():
    def listing(url, body):
        if body["searchText"] != "machine learning":
            return {"total": 0, "jobPostings": []}
        return {"total": 2, "jobPostings": [
            {"title": "Machine Learning Engineer", "externalPath": "/job/a"},
            {"title": "Payroll Coordinator", "externalPath": "/job/b"}]}
    client = FakeClient({"/jobs": listing, "/job/a": FX["workday_detail"]})
    jobs = careers.fetch_workday("tempus/5/Tempus_Careers", "Tempus AI", watch._title_wanted, client)
    assert len(jobs) == 1 and jobs[0].company == "Tempus AI"
    assert client.calls[0] == ("visit", "https://tempus.wd5.myworkdayjobs.com/en-US/Tempus_Careers")
    assert not any("/job/b" in c[1] for c in client.calls)


def test_fetch_workday_pages_and_caps_details():
    def listing(url, body):
        off = body["offset"]
        return {"total": 45, "jobPostings": [{"title": "ML Engineer", "externalPath": f"/job/{off + i}"}
                                             for i in range(20)]}
    client = FakeClient({"/jobs": listing, "/job/": FX["workday_detail"]})
    jobs = careers.fetch_workday("t/1/S", "T", lambda t: True, client, queries=("ml",), pages=2, max_details=5)
    pages = [c for c in client.calls if c[0] == "call" and c[1].endswith("/jobs")]
    assert len(pages) == 2 and len(jobs) == 5


def test_fetch_oracle_bamboohr_recruitee_eightfold():
    oracle = FakeClient({"recruitingCEJobRequisitions?": FX["oracle_list"],
                         "recruitingCEJobRequisitionDetails": FX["oracle_detail"]})
    assert careers.fetch_oracle("careersearch.stanford.edu/CX_1", "Stanford", lambda t: True, oracle, queries=("ml",))
    bamboo = FakeClient({"/careers/list": FX["bamboo_list"], "/detail": FX["bamboo_detail"]})
    got = careers.fetch_bamboohr("proscia", "Proscia", watch._title_wanted, bamboo)
    assert [j.title for j in got] == ["Senior Software Engineer"]  # the marketing role isn't fetched
    rec = FakeClient({"recruitee.com/api/offers": FX["recruitee"]})
    assert len(careers.fetch_recruitee("deephealth", "DeepHealth", watch._title_wanted, rec)) == 2
    ef = FakeClient({"/api/pcsx/search": FX["eightfold_list"], "/api/pcsx/position_details": FX["eightfold_detail"]})
    assert len(careers.fetch_eightfold("apply.careers.microsoft.com/microsoft.com", "Microsoft",
                                       lambda t: True, ef, queries=("ml",))) == 2


# ---------- watchlist, role filter, NEW ----------

def test_parse_watchlist(tmp_path):
    p = tmp_path / "w.txt"
    p.write_text("# comment\n1 | Tempus | workday:tempus/5/Tempus_Careers | https://x\n"
                 "3 | Google | search\nX | Bad | greenhouse:x\n2 | Bad | myspace:x\n", encoding="utf-8")
    companies, problems = watch.read_watchlist(p)
    assert [(c.tier, c.name, c.kind) for c in companies] == [(1, "Tempus", "workday"), (3, "Google", "search")]
    assert len(problems) == 2 and "line 4" in problems[0]


def test_shipped_watchlist_parses():
    companies, problems = watch.read_watchlist(Path(__file__).parent.parent / "watchlist.txt")
    assert problems == [] and len(companies) == 36  # Roche + Genentech share one board
    assert {c.tier for c in companies} == {1, 2, 3}


@pytest.mark.parametrize("title, ok", [
    ("Machine Learning Engineer", True), ("Computer Vision Scientist", True), ("AI Engineer", True),
    ("Data Scientist II", True), ("Imaging Scientist", True), ("Research Engineer, Perception", True),
    ("Payroll Coordinator", False), ("Registered Nurse", False), ("Chair, Department of Medicine", False),
])
def test_relevant_role_titles(title, ok):
    assert watch.is_relevant_role(title, score_text("")) is ok


def test_technical_title_with_dino_keywords_counts():
    assert watch.is_relevant_role("Software Engineer", score_text("work on whole slide images"))
    assert not watch.is_relevant_role("Account Manager", score_text("whole slide images"))


def test_watch_mode_in_pipeline():
    ml = Job("workday", "Machine Learning Engineer", "Tempus", "u", "Python. 2+ years of experience.")
    assert evaluate(ml, Options(mode="watch")) is None and ml.company_url == "u"
    clerk = Job("workday", "Billing Clerk", "Tempus", "u2", "Billing.")
    assert evaluate(clerk, Options(mode="watch")).startswith("keywords: not an ML")


def test_mark_new(tmp_path):
    seen = tmp_path / "seen.json"
    a, b = Job("x", "ML Engineer", "A", "u1"), Job("x", "CV Engineer", "B", "u2")
    assert watch.mark_new([a], seen, date(2026, 12, 1)) == 0 and not a.is_new  # first check = baseline
    a2, b2 = Job("x", "ML Engineer", "A", "u1"), Job("x", "CV Engineer", "B", "u2")
    assert watch.mark_new([a2, b2], seen, date(2026, 12, 2)) == 1
    assert not a2.is_new and a2.first_seen == "2026-12-01" and b2.is_new and b2.first_seen == "2026-12-02"
    b3 = Job("x", "CV Engineer", "B", "u2")
    assert watch.mark_new([b3], seen, date(2026, 12, 2)) == 0 and not b3.is_new  # same day, checked again


def test_search_company_keeps_only_that_company(monkeypatch):
    rows = [Job("jobspy", "ML Scientist", "Broad Institute of MIT and Harvard", "u1"),
            Job("jobspy", "ML Scientist", "Some Recruiter", "u2")]
    seen = {}

    def fake_fetch(terms, where, sites, results_wanted, days, quote):
        seen.update(terms=terms, quote=quote)
        return FetchResult(rows, ["jobs per site: indeed 2"])
    monkeypatch.setattr(watch.jobspy_src, "fetch", fake_fetch)
    got = watch.search_company(watch.Company(1, "Broad Institute", "search", ""))
    assert [j.company for j in got.jobs] == ["Broad Institute of MIT and Harvard"]
    assert seen["quote"] is False and seen["terms"][0].startswith('"Broad Institute"')


def test_run_watch_end_to_end(tmp_path):
    wl = tmp_path / "w.txt"
    wl.write_text("1 | Acme | greenhouse:acme\n3 | Beta | greenhouse:beta\n", encoding="utf-8")
    desc = "Build deep learning models. 1+ years of experience."

    def factory(companies, tiers, where, days):
        out = {}
        for c in companies:
            if tiers and c.tier not in tiers:
                continue
            jobs = [Job("greenhouse", "Machine Learning Engineer", c.name, f"https://x/{c.name}", desc),
                    Job("greenhouse", "Office Manager", c.name, f"https://x/{c.name}/om", "Office.")]
            for j in jobs:
                j.priority = c.tier
            out[c.name] = lambda jobs=jobs: jobs
        return out
    args = cli.build_parser().parse_args(["watch", "--watchlist", str(wl), "--no-files"])
    args.seen_file = tmp_path / "seen.json"
    result, opts, new = cli.run_watch(args, fetcher_factory=factory)
    assert [j.company for j in result.kept] == ["Acme", "Beta"] and new == 0
    assert opts.mode == "watch" and opts.days is None
    assert {r.name for r in result.reports} == {"Acme", "Beta"}
    args.tiers = [1]
    result, _, _ = cli.run_watch(args, fetcher_factory=factory)
    assert [j.company for j in result.kept] == ["Acme"]


def test_watch_cli_defaults():
    a = cli.build_parser().parse_args(["watch"])
    assert a.watchlist == "watchlist.txt" and a.days == 0 and a.tiers is None and a.max_years == 3
    assert cli.build_parser().parse_args(["watch", "--tiers", "1,2"]).tiers == [1, 2]


# Live run 2026-12-17: clinical imaging jobs got through on the word "imaging".
@pytest.mark.parametrize("title", ["Supervisor Imaging Operations, Breast Imaging", "Imaging Tech - MRI Preferred",
                                   "Nuclear Medicine Supervisor, Imaging Operations",
                                   "Data Processing Specialist - Thoracic Surgery"])
def test_clinical_imaging_titles_are_not_ml_roles(title):
    assert not watch.is_relevant_role(title, score_text("medical imaging department"))


@pytest.mark.parametrize("title", ["Imaging Scientist", "Medical Imaging AI Engineer", "Research Engineer, Imaging",
                                   "Imaging Data Engineer"])
def test_imaging_science_titles_still_count(title):
    assert watch.is_relevant_role(title, score_text(""))


def test_client_retries_connection_errors(monkeypatch):
    import requests
    calls = {"n": 0}

    class Resp:
        status_code = 200
        def json(self):
            return {"ok": True}

    def flaky(self, method, url, **kw):
        calls["n"] += 1
        if calls["n"] < 3:
            raise requests.ConnectionError("reset")
        return Resp()
    monkeypatch.setattr(requests.Session, "request", flaky)
    monkeypatch.setattr(careers.time, "sleep", lambda s: None)
    assert careers.Client().get_json("https://x.example/api") == {"ok": True} and calls["n"] == 3
