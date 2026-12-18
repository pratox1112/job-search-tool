"""Two links per job: where we found it (url) and the employer's own posting (company_url)."""

import pytest

from dinojobs import links
from dinojobs.models import Job
from dinojobs.pipeline import dedupe
from dinojobs.sources import jobspy_src, jsearch, serpapi


@pytest.mark.parametrize("url", [
    "https://www.indeed.com/viewjob?jk=1", "https://www.linkedin.com/jobs/view/1",
    "https://www.glassdoor.com/job-listing/x", "https://www.ziprecruiter.com/c/x",
    "https://www.jobleads.com/us/job/x", "https://trabajo.org/job-1", "https://www.fastweb.com/x",
    "https://www.google.com/search?ibp=htl;jobs", "",
])
def test_aggregators(url):
    assert not links.is_company_link(url)


@pytest.mark.parametrize("url", [
    "https://jobs.merck.com/us/en/job/R418980/x", "https://mdanderson.wd1.myworkdayjobs.com/x",
    "https://boards.greenhouse.io/physicsx/jobs/1", "https://jobs.lever.co/artera/1",
    "https://careers.mayoclinic.org/job/1",
])
def test_company_links(url):
    assert links.is_company_link(url)


def test_pick_prefers_careers_system_or_company_name():
    opts = ["https://www.linkedin.com/jobs/view/1", "https://www.some-board.com/x",
            "https://acme.wd5.myworkdayjobs.com/en-US/careers/job/1"]
    assert links.pick_company_link(opts, "Acme Corp") == opts[2]
    assert links.pick_company_link(["https://www.indeed.com/x", "https://careers.acme.com/1"], "Acme") \
        == "https://careers.acme.com/1"
    assert links.pick_company_link(["https://www.indeed.com/x"], "Acme") == ""


def test_jobspy_uses_job_url_direct():
    rows = [{"title": "ML Engineer", "company": "Acme", "site": "indeed",
             "job_url": "https://www.indeed.com/viewjob?jk=1",
             "job_url_direct": "https://acme.wd1.myworkdayjobs.com/job/1"},
            {"title": "CV Engineer", "company": "Beta", "site": "linkedin",
             "job_url": "https://www.linkedin.com/jobs/view/2", "job_url_direct": None}]
    a, b = jobspy_src.rows_to_jobs(rows)
    assert a.url == "https://www.indeed.com/viewjob?jk=1"
    assert a.company_url == "https://acme.wd1.myworkdayjobs.com/job/1"
    assert b.company_url == ""


def test_google_jobs_splits_apply_options():
    data = {"jobs_results": [{
        "title": "ML Engineer", "company_name": "Acme", "description": "d",
        "share_link": "https://www.google.com/search?ibp=htl;jobs#x",
        "apply_options": [{"title": "LinkedIn", "link": "https://www.linkedin.com/jobs/view/1"},
                          {"title": "Acme Careers", "link": "https://careers.acme.com/jobs/1"}]}]}
    (j,) = serpapi.parse_google_jobs(data)
    assert j.url == "https://www.linkedin.com/jobs/view/1"
    assert j.company_url == "https://careers.acme.com/jobs/1"


def test_jsearch_company_site_link_counts_as_company_link():
    data = {"data": {"jobs": [
        {"job_title": "Scientist", "employer_name": "Merck", "job_publisher": "Merck Careers",
         "job_apply_link": "https://jobs.merck.com/us/en/job/R1"},
        {"job_title": "Engineer", "employer_name": "Acme", "job_publisher": "LinkedIn",
         "job_apply_link": "https://www.linkedin.com/jobs/view/9",
         "apply_options": [{"publisher": "Acme", "apply_link": "https://acme.com/careers/9", "is_direct": True}]},
    ]}}
    merck, acme = jsearch.parse(data)
    assert merck.url == merck.company_url == "https://jobs.merck.com/us/en/job/R1"
    assert acme.url == "https://www.linkedin.com/jobs/view/9" and acme.company_url == "https://acme.com/careers/9"


def test_dedupe_keeps_a_company_link_from_a_duplicate():
    a = Job("jsearch", "ML Engineer", "Acme", "https://www.linkedin.com/jobs/view/1", "long description")
    b = Job("jobspy", "ML Engineer", "Acme", "https://www.indeed.com/x", "d",
            company_url="https://careers.acme.com/1")
    (best,) = dedupe([a, b])
    assert best.url.startswith("https://www.linkedin") and best.company_url == "https://careers.acme.com/1"


def test_tracking_redirects_are_unwrapped():
    wrapped = ("https://jsv3.recruitics.com/redirect?rx_cid=3708&rx_jobId=184280"
               "&rx_url=https%3A%2F%2Fmdanderson.wd1.myworkdayjobs.com%2Fen-US%2FMDACareers%2Fjob%2F184280")
    assert links.unwrap(wrapped) == "https://mdanderson.wd1.myworkdayjobs.com/en-US/MDACareers/job/184280"
    assert links.unwrap("https://careers.acme.com/1?utm=x") == "https://careers.acme.com/1?utm=x"
    row = {"title": "Scientist", "company": "MD Anderson", "site": "indeed",
           "job_url": "https://www.indeed.com/viewjob?jk=5", "job_url_direct": wrapped}
    (j,) = jobspy_src.rows_to_jobs([row])
    assert j.company_url.startswith("https://mdanderson.wd1.myworkdayjobs.com/")
