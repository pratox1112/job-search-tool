"""Smoke test for the Streamlit page (skipped if streamlit isn't installed). Offline via fake_api."""

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

from . import fixtures as fx  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def _by_label(widgets, text):
    return next(w for w in widgets if text in w.label)


def test_app_runs_search_and_shows_results(fake_api, monkeypatch, tmp_path):
    from dinojobs import boards, cli
    from dinojobs.sources import jobspy_src

    monkeypatch.setattr(jobspy_src, "available", lambda: False)
    test_companies = tmp_path / "companies.txt"
    test_companies.write_text("greenhouse:acme  # Acme\nashby:pano-ai  # Pano AI\nlever:zoox  # Zoox\n",
                              encoding="utf-8")
    real_read = boards.read_companies

    def read_test_companies(path):  # never depend on (or touch) the real companies.txt
        return real_read(test_companies)

    monkeypatch.setattr(boards, "read_companies", read_test_companies)
    monkeypatch.setattr(cli, "read_companies", read_test_companies)

    fake_api({"boards-api.greenhouse.io": fx.GREENHOUSE, "api.ashbyhq.com": fx.ASHBY,
              "api.lever.co": fx.LEVER, "search_by_date": fx.HN_SEARCH, "items/": fx.HN_ITEM})

    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert any("No DINO search yet" in i.value for i in at.info)
    assert any("No company check yet" in i.value for i in at.info)

    _by_label(at.radio, "Mode").set_value("strict")  # fixture dates are fixed: pin mode, any age
    _by_label(at.number_input, "Posted in the last").set_value(0)
    _by_label(at.multiselect, "Sources").set_value(["ats", "hn"])  # ats is opt-in now
    _by_label(at.checkbox, "Also save CSV").uncheck()
    _by_label(at.button, "Run search").click()
    at.run()
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Matches"] == "3" and metrics["Near misses"] == "2"
    tables = [df.value for df in at.dataframe]
    titles = set().union(*(set(t["title"]) for t in tables if "title" in t))
    assert {"Founding ML Engineer", "Computer Vision Scientist"} <= titles


def test_app_company_watch_tab(monkeypatch):
    from dinojobs import cli
    from dinojobs.models import Job
    from dinojobs.pipeline import Options, Result, SourceReport

    seen = {}

    def fake_run_watch(args):
        seen["tiers"] = args.tiers
        j = Job("workday", "Machine Learning Engineer", "Tempus AI", "https://tempus.wd5.myworkdayjobs.com/x",
                "desc", priority=1, is_new=True, first_seen="2026-12-17", company_url="https://tempus.wd5.myworkdayjobs.com/x")
        return Result([j], [], [SourceReport("Tempus AI", fetched=5, matched=1, kept=1)]), Options(mode="watch"), 1

    monkeypatch.setattr(cli, "run_watch", fake_run_watch)
    at = AppTest.from_file(APP, default_timeout=30).run()
    _by_label(at.multiselect, "Company tiers").set_value([1])
    for cb in at.checkbox:
        if "Also save CSV" in cb.label:
            cb.uncheck()
    _by_label(at.button, "Check companies").click()
    at.run()
    assert not at.exception and seen["tiers"] == [1]
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["New since last check"] == "1" and metrics["Matches"] == "1"
    table = next(df.value for df in at.dataframe if "new" in df.value)
    assert list(table["new"]) == ["NEW"] and list(table["company tier"]) == [1]
