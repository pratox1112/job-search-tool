import csv

import pytest
from rich.console import Console

from dinojobs import cli
from dinojobs.boards import read_companies
from dinojobs.sources import jobspy_src

from . import fixtures as fx

# Fixture dates are fixed, so tests that check filtering pin the mode and turn off the 7-day default.
STRICT_ANY_AGE = ["--mode", "strict", "--days", "0"]


def test_owner_defaults_broad_last_7_days():
    args = cli.build_parser().parse_args(["search"])
    assert (args.mode, args.days, args.max_years, args.degree) == ("broad", 7, 3, "ms")
    assert cli.options_from_args(cli.build_parser().parse_args(["search", "--days", "0"])).days is None


@pytest.fixture
def console():
    return Console(record=True, width=200, color_system=None)


@pytest.fixture
def companies(tmp_path):
    f = tmp_path / "companies.txt"
    f.write_text("greenhouse:acme  # Acme\nashby:pano-ai  # Pano AI\nlever:zoox  # Zoox\n", encoding="utf-8")
    return f


@pytest.fixture(autouse=True)
def no_jobspy(monkeypatch):
    monkeypatch.setattr(jobspy_src, "available", lambda: False)


def test_default_command_is_search_and_writes_files(fake_api, companies, tmp_path, console):
    fake_api({"boards-api.greenhouse.io": fx.GREENHOUSE, "api.ashbyhq.com": fx.ASHBY,
              "api.lever.co": fx.LEVER, "search_by_date": fx.HN_SEARCH, "items/": fx.HN_ITEM})
    out = tmp_path / "results"
    code = cli.main(["--sources", "ats,hn,jobspy,gjobs,jsearch", "--companies", str(companies),
                     "--out-dir", str(out), *STRICT_ANY_AGE], console)
    text = console.export_text()
    assert code == 0
    for title in ("Machine Learning Engineer, Vision", "Founding ML Engineer", "ML Research Engineer"):
        assert title in text
    assert "skipped: python-jobspy not installed" in text and "skipped: no SERPAPI_API_KEY" in text
    assert "near miss" in text  # Zoox (6 yrs for MS) and the senior role are filtered out
    csv_file = next(out.glob("dino_jobs_strict_*.csv"))
    rows = list(csv.DictReader(csv_file.open(encoding="utf-8-sig")))
    kept = [r for r in rows if r["status"] == "kept"]
    assert len(kept) == 3 and kept[0]["tier"] == "1"
    reasons = {r["company"]: r["reason"] for r in rows if r["status"] == "dropped"}
    assert reasons["Zoox"] == "requires 6 yrs (max 3)"
    # DINOv2-only posting: a near miss in strict mode (company falls back to the board label).
    assert reasons["Acme"] == "keywords: not enough for --mode strict"
    html = next(out.glob("dino_jobs_strict_*.html")).read_text(encoding="utf-8")
    assert "prefers-color-scheme: dark" in html and "Filtered out" in html


def test_show_dropped_and_phd(fake_api, companies, console):
    fake_api({"api.lever.co": fx.LEVER, "boards-api": {"jobs": []}, "api.ashbyhq.com": {"jobs": []}})
    code = cli.main(["search", "--sources", "ats", "--companies", str(companies), "--degree", "phd",
                     "--no-files", *STRICT_ANY_AGE], console)
    text = console.export_text()
    assert code == 0 and "Computer Vision Scientist" in text.split("Matches")[1]


def test_strict_empty_explains(fake_api, companies, console):
    fake_api({"boards-api": {"jobs": []}, "api.ashbyhq.com": {"jobs": []}, "api.lever.co": fx.LEVER})
    cli.main(["--sources", "ats", "--companies", str(companies), "--no-files", "--show-dropped",
              *STRICT_ANY_AGE], console)
    text = console.export_text()
    assert "No postings passed every filter" in text and "--mode dino" in text
    assert "requires 6 yrs (max 3)" in text


def test_every_source_failing_returns_1(fake_api, companies, console):
    fake_api({})
    code = cli.main(["--sources", "ats,hn", "--companies", str(companies), "--no-files"], console)
    assert code == 1 and "error:" in console.export_text()


def test_unknown_source(console):
    assert cli.main(["--sources", "monster"], console) == 2


def test_resolve_sources(monkeypatch):
    active, skipped = cli.resolve_sources(None)
    assert active == ["hn"]  # company boards (ats) are opt-in; the rest need a package or key
    assert {r.name for r in skipped} == {"jobspy", "gjobs", "jsearch"}
    monkeypatch.setenv("SERPAPI_KEY", "x")
    monkeypatch.setenv("JSEARCH_API_KEY", "y")
    monkeypatch.setattr(jobspy_src, "available", lambda: True)
    active, _ = cli.resolve_sources(None)
    assert active == ["jobspy", "gjobs", "jsearch", "hn"]
    active, _ = cli.resolve_sources(["all"])
    assert active == ["jobspy", "gjobs", "jsearch", "hn", "ats", "discover"]


def test_keyed_sources_get_the_key(fake_api, monkeypatch, companies, console):
    monkeypatch.setenv("SERPAPI_API_KEY", "SERPKEY")
    monkeypatch.setenv("RAPIDAPI_KEY", "RAPIDKEY")
    calls = fake_api({"serpapi.com": fx.SERP_GOOGLE_JOBS | {"serpapi_pagination": {}},
                      "jsearch": fx.JSEARCH})
    code = cli.main(["--sources", "gjobs,jsearch", "--companies", str(companies), "--no-files"], console)
    assert code == 0
    assert any(p.get("api_key") == "SERPKEY" for _, p, _ in calls)
    assert any(h.get("X-RapidAPI-Key") == "RAPIDKEY" for _, _, h in calls)
    assert "Orbital Eye" in console.export_text()


def test_add(companies, console):
    assert cli.main(["add", "https://jobs.ashbyhq.com/boon/123", "--label", "Boon",
                     "--companies", str(companies)], console) == 0
    assert cli.main(["add", "ashby:boon", "--companies", str(companies)], console) == 0
    assert "already" in console.export_text()
    assert [b.spec for b in read_companies(companies)[0]][-1] == "ashby:boon"
    assert cli.main(["add", "https://zoox.com/careers", "--companies", str(companies)], console) == 2


def test_check(fake_api, companies, console):
    fake_api({"boards-api.greenhouse.io": fx.GREENHOUSE, "api.ashbyhq.com": fx.ASHBY})
    code = cli.main(["check", "--companies", str(companies)], console)
    text = console.export_text()
    assert code == 1 and "2/3 boards responded" in text and "404" in text
