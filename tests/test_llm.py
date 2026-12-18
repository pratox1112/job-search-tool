"""LLM fit check, offline: a fake client stands in for Claude Code, and subprocess.run is faked."""

import json
import subprocess

import pytest

from dinojobs import cli, llm
from dinojobs.llm import Assessment, decide
from dinojobs.models import Job


def A(**kw):
    base = dict(degree_ok="yes", min_years=2, senior=False, rules=[], reason="MS + 2 yrs")
    base.update(kw)
    return Assessment(**base)


@pytest.mark.parametrize("a, fit, why", [
    (A(), "fit", "MS + 2 yrs"),
    (A(degree_ok="no", reason="PhD required"), "reject", "needs more than a MS"),
    (A(min_years=5), "reject", "requires 5 yrs"),
    (A(senior=True), "reject", "senior role"),
    (A(rules=[{"rule": "No clearance", "verdict": "fail", "evidence": "TS/SCI required"}]),
     "reject", 'fails rule "No clearance" (TS/SCI required)'),
    (A(degree_ok="unclear"), "unclear", "not stated: degree"),
    (A(min_years=None), "unclear", "not stated: years"),
    (A(rules=[{"rule": "Sponsors visas", "verdict": "unclear", "evidence": "not stated"}]),
     "unclear", "not stated: Sponsors visas"),
])
def test_decide(a, fit, why):
    got_fit, got_why = decide(a, "ms", 3, allow_senior=False)
    assert got_fit == fit and why in got_why


def test_decide_lists_every_problem():
    a = A(senior=True, rules=[{"rule": "No clearance", "verdict": "fail", "evidence": "TS/SCI"}])
    fit, why = decide(a, "ms", 3, allow_senior=False)
    assert fit == "reject" and "senior role" in why and "No clearance" in why


def test_prompt_says_silence_passes_a_rule():
    assert "never mentions the topic" in llm.build_system("ms", 3, False, ["No clearance."])


def test_decide_allow_senior_and_years_at_limit():
    assert decide(A(senior=True, min_years=3), "ms", 3, allow_senior=True)[0] == "fit"


def test_from_dict_tolerates_bad_values():
    a = Assessment.from_dict({"degree_ok": "yes", "min_years": "3", "senior": 0, "rules": None})
    assert a.min_years is None and a.senior is False and a.rules == []


def test_read_rules(tmp_path):
    p = tmp_path / "fit_rules.txt"
    p.write_text("# comment\n\n- No clearance required.\n* Full-time role.\nSponsors visas.\n", encoding="utf-8")
    assert llm.read_rules(p) == ["No clearance required.", "Full-time role.", "Sponsors visas."]
    assert llm.read_rules(tmp_path / "missing.txt") == []


def test_build_system_numbers_rules_and_names_degree():
    s = llm.build_system("ms", 3, False, ["No clearance required.", "Full-time role."])
    assert "master's degree" in s and "1. No clearance required.\n2. Full-time role." in s
    assert "(none" in llm.build_system("ms", 3, False, [])


class FakeClient:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def assess(self, system, text):
        self.calls.append(text)
        for company, ans in self.answers.items():
            if f"Company: {company}" in text:
                if isinstance(ans, Exception):
                    raise ans
                return ans
        raise AssertionError("unexpected job")


def job(company, years=None):
    return Job("greenhouse", "ML Engineer", company, f"https://x/{company}", "desc", years=years)


ANSWERS = {
    "Fit": {"degree_ok": "yes", "min_years": 1, "senior": False, "rules": [], "reason": "MS ok"},
    "PhdOnly": {"degree_ok": "no", "min_years": None, "senior": False, "rules": [], "reason": "PhD required"},
    "Clear": {"degree_ok": "yes", "min_years": 0, "senior": False, "reason": "needs clearance",
              "rules": [{"rule": "No clearance", "verdict": "fail", "evidence": "active TS clearance"}]},
    "Quiet": {"degree_ok": "unclear", "min_years": None, "senior": False, "rules": [], "reason": "nothing stated"},
}


def test_refiner_drops_flags_and_fills_years(tmp_path):
    client = FakeClient(ANSWERS)
    refine = llm.make_refiner("opus", "ms", 3, False, client=client, cache_dir=tmp_path,
                              rules_path=tmp_path / "none.txt")
    jobs = [job("Fit"), job("PhdOnly"), job("Clear"), job("Quiet")]
    drops = dict((j.company, r) for j, r in refine(jobs))
    assert set(drops) == {"PhdOnly", "Clear"}
    assert drops["PhdOnly"].startswith("llm: needs more than a MS")
    fit = {j.company: j for j in jobs}
    assert fit["Fit"].fit == "fit" and fit["Fit"].years == 1
    assert fit["Quiet"].fit == "unclear" and any("llm unclear" in f for f in fit["Quiet"].flags)


def test_refiner_keeps_rule_based_years():
    j = job("Fit", years=2)
    llm.make_refiner("opus", "ms", 3, False, client=FakeClient(ANSWERS), cache_dir=None)([j])
    assert j.years == 2


def test_refiner_caches_answers(tmp_path):
    first = FakeClient(ANSWERS)
    llm.make_refiner("opus", "ms", 3, False, client=first, cache_dir=tmp_path)([job("Fit")])
    second = FakeClient(ANSWERS)
    j = job("Fit")
    llm.make_refiner("opus", "ms", 3, False, client=second, cache_dir=tmp_path)([j])
    assert len(first.calls) == 1 and second.calls == [] and j.fit == "fit"
    # A different model or different rules is a different question: not served from cache.
    third = FakeClient(ANSWERS)
    llm.make_refiner("haiku", "ms", 3, False, client=third, cache_dir=tmp_path)([job("Fit")])
    assert len(third.calls) == 1


def test_refiner_error_keeps_job_and_is_not_cached(tmp_path):
    client = FakeClient({"Fit": RuntimeError("claude exited 1: not logged in")})
    j = job("Fit")
    assert llm.make_refiner("opus", "ms", 3, False, client=client, cache_dir=tmp_path)([j]) == []
    assert j.fit == "error" and "not logged in" in j.flags[-1]
    assert not list(tmp_path.iterdir())


def test_refiner_respects_max_jobs():
    client = FakeClient(ANSWERS)
    jobs = [job("Fit"), job("PhdOnly")]
    drops = llm.make_refiner("opus", "ms", 3, False, max_jobs=1, client=client, cache_dir=None)(jobs)
    assert drops == [] and jobs[1].fit == "not checked" and len(client.calls) == 1


def _fake_run(stdout, code=0, seen=None):
    def run(cmd, **kw):
        if seen is not None:
            seen.update(cmd=cmd, **kw)
        return subprocess.CompletedProcess(cmd, code, stdout=stdout, stderr="boom")
    return run


def test_claude_code_parses_structured_output(monkeypatch):
    seen = {}
    out = {"is_error": False, "result": "...", "structured_output": ANSWERS["Fit"]}
    monkeypatch.setattr(llm.subprocess, "run", _fake_run(json.dumps(out), seen=seen))
    got = llm.ClaudeCode("haiku", exe="claude.exe").assess("SYS", "posting")
    assert got == ANSWERS["Fit"]
    cmd = seen["cmd"]
    assert cmd[cmd.index("--tools") + 1] == "" and cmd[cmd.index("--model") + 1] == "haiku"
    assert "--no-session-persistence" in cmd and "--strict-mcp-config" in cmd
    assert seen["input"] == "posting" and seen["cwd"] != str(cli.Path.cwd())


@pytest.mark.parametrize("stdout, msg", [
    ("not json", "claude exited 1"),
    (json.dumps({"is_error": True, "result": "Credit balance too low"}), "Credit balance too low"),
    (json.dumps({"is_error": False, "result": "plain text"}), "plain text"),
])
def test_claude_code_errors(monkeypatch, stdout, msg):
    monkeypatch.setattr(llm.subprocess, "run", _fake_run(stdout, code=1))
    with pytest.raises(RuntimeError, match=msg):
        llm.ClaudeCode("opus", exe="claude.exe").assess("SYS", "posting")


def test_cli_llm_flag_defaults_to_opus():
    p = cli.build_parser()
    assert p.parse_args(["search", "--llm"]).llm == "opus"
    assert p.parse_args(["search", "--llm", "haiku"]).llm == "haiku"
    assert p.parse_args(["search"]).llm is None


def test_cli_llm_without_claude_code_is_a_setup_error(monkeypatch):
    monkeypatch.setattr(llm, "find_runner", lambda: None)
    args = cli.build_parser().parse_args(["search", "--llm", "--sources", "hn"])
    with pytest.raises(cli.SetupError, match="Claude Code"):
        cli.run_search(args)
