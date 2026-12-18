from datetime import datetime, timezone

from dinojobs.models import FetchResult, Job
from dinojobs.pipeline import UNKNOWN_YEARS, Options, dedupe, evaluate, run

NOW = datetime(2026, 12, 16, tzinfo=timezone.utc)


def job(title="ML Engineer", company="Acme", desc="We use DINOv3. 2+ years of experience.",
        source="greenhouse", **kw):
    return Job(source=source, title=title, company=company, url=f"https://x/{source}/{title}",
               description=desc, **kw)


def test_kept_job_is_annotated():
    j = job()
    assert evaluate(j, Options()) is None
    assert j.tier == 1 and j.years == 2 and "DINOv3" in j.matched


def test_strict_drops_dinov2_but_dino_mode_keeps_it():
    assert evaluate(job(desc="DINOv2 features. 1 year of experience."), Options()).startswith("keywords")
    assert evaluate(job(desc="DINOv2 features. 1 year of experience."), Options(mode="dino")) is None


def test_exclude_title():
    assert evaluate(job(title="ML Intern"), Options(exclude_title=["intern"])) == "title excluded: intern"


def test_senior_title_dropped_unless_allowed():
    assert evaluate(job(title="Senior ML Engineer"), Options()) == "senior title"
    assert evaluate(job(title="Senior ML Engineer"), Options(allow_senior=True)) is None


def test_too_many_years_dropped():
    assert evaluate(job(desc="DINOv3. 5+ years of experience."), Options()) == "requires 5 yrs (max 3)"
    assert evaluate(job(desc="DINOv3. 5+ years of experience."), Options(max_years=5)) is None


def test_degree_changes_outcome():
    desc = "DINOv3. MS or PhD with 6+ years of experience (PhD with 3+)"
    assert evaluate(job(desc=desc), Options()) is not None
    assert evaluate(job(desc=desc), Options(degree="phd")) is None


def test_unknown_experience_is_kept_and_flagged():
    j = job(desc="We use DINOv3.")
    assert evaluate(j, Options()) is None
    assert j.years is None and UNKNOWN_YEARS in j.flags


def test_location_filter_keeps_unknown_and_remote():
    opts = Options(location=["Boston", "NY"])
    assert evaluate(job(location="Boston, MA"), opts) is None
    assert evaluate(job(location=""), opts) is None
    assert evaluate(job(location="Remote - US"), opts) is None
    assert evaluate(job(location="Austin, TX", remote=True), opts) is None
    assert evaluate(job(location="Austin, TX"), opts) == "location: Austin, TX"


def test_remote_only():
    assert evaluate(job(location="Austin, TX"), Options(remote=True)) == "not remote"
    assert evaluate(job(location="Remote"), Options(remote=True)) is None


def test_days_filter_only_when_date_known():
    old = datetime(2026, 10, 1, tzinfo=timezone.utc)
    assert "older than 30 days" in evaluate(job(posted=old), Options(days=30), NOW)
    assert evaluate(job(posted=None), Options(days=30), NOW) is None


def test_dedupe_prefers_source_then_longer_description():
    a = job(source="jobspy", company="Acme", desc="DINOv3 " * 50)
    b = job(source="greenhouse", company="ACME")
    c = job(source="lever", company="acme")
    out = dedupe([a, b, c])
    assert len(out) == 1 and out[0] is b and out[0].also_on == ["lever", "jobspy"]
    short, long_ = job(source="hn", desc="DINOv3"), job(source="hn", desc="DINOv3 longer")
    assert dedupe([short, long_])[0] is long_


def test_dedupe_keeps_inc_and_plain_separate():
    # Exact normalized match only; Phase 3 may change this deliberately.
    assert len(dedupe([job(company="Acme Robotics, Inc"), job(company="Acme Robotics")])) == 2


def test_run_ranks_reports_and_survives_broken_source():
    def good():
        return [
            job("Vision Engineer", "B", "DINOv3. 3 years of experience."),
            job("ML Engineer", "A", "DINOv3 and self-supervised. 1 year of experience."),
            job("Senior ML Engineer", "C", "DINOv3."),
            job("Backend Engineer", "D", "Go and Postgres."),
        ]

    def partial():
        return FetchResult([job("ML Engineer", "A", "DINOv3", source="lever")], ["one board failed"])

    def broken():
        raise RuntimeError("boom")

    res = run({"ats": good, "lever": partial, "broken": broken}, Options(), now=NOW)
    assert [j.company for j in res.kept] == ["A", "B"]
    assert res.kept[0].also_on == ["lever"]
    assert [(d.job.company, d.reason) for d in res.dropped] == [("C", "senior title")]
    reports = {r.name: r for r in res.reports}
    assert (reports["ats"].fetched, reports["ats"].matched, reports["ats"].kept) == (4, 3, 2)
    assert reports["lever"].warnings == ["one board failed"] and reports["lever"].kept == 0
    assert reports["broken"].error == "boom" and reports["broken"].fetched == 0


def test_run_applies_refiner():
    def fetch():
        return [job("ML Engineer", "A"), job("CV Engineer", "B")]

    def refine(jobs):
        return [(j, "llm: senior") for j in jobs if j.company == "B"]

    res = run({"ats": fetch}, Options(), refine=refine)
    assert [j.company for j in res.kept] == ["A"]
    assert res.dropped[0].reason == "llm: senior"


def test_intern_and_postdoc_titles_dropped_unless_allowed():
    desc = "We use DINOv3 for medical imaging."
    intern = Job("greenhouse", "Computer Vision Intern", "A", "u1", desc)
    assert evaluate(intern, Options()).startswith("title: internship")
    assert evaluate(Job("greenhouse", "Computer Vision Intern", "A", "u1", desc),
                    Options(allow_student_roles=True)) is None
