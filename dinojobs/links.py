"""Tell job-board / aggregator links apart from the employer's own posting.

Owner (2026-12-17): show two links per job, the site we found it on and the company's own page.
A "company link" is any link that isn't a known job board: the company's careers site, or its own
applicant-tracking page (Workday, Greenhouse, Lever, iCIMS, ...), which is the real employer posting.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

# Job boards and aggregators: a link here is NOT the employer's own posting.
AGGREGATORS = (
    "indeed.", "linkedin.", "glassdoor.", "ziprecruiter.", "monster.", "simplyhired.", "careerbuilder.",
    "talent.com", "jooble.", "adzuna.", "lensa.", "jobleads.", "trabajo.org", "fastweb.", "builtin",
    "dice.com", "snagajob.", "theladders.", "jobright.", "wellfound.", "google.", "joinhandshake.",
    "handshake.", "salary.com", "learn4good.", "recruit.net", "jobilize.", "tealhq.", "careerjet.",
    "jobget.", "whatjobs.", "bebee.", "ycombinator.com", "workingnomads.", "remoterocketship.",
    "himalayas.", "levels.fyi", "otta.", "welcometothejungle.", "jobsora.", "neuvoo.", "ladders.",
    "dailyremote.", "jobgether.", "flexjobs.", "virtualvocations.", "joblist.", "upwork.", "hiringcafe.",
    "hiring.cafe", "startup.jobs", "ai-jobs.net", "aijobs.", "mendeley.", "nature.com/naturecareers",
    "sciencecareers.", "higheredjobs.", "academicjobsonline.", "insidehighered.", "chronicle.com",
    "usajobs.", "clearancejobs.", "diversityjobs.", "jobs.wellfound", "ripplematch.", "untapped.",
)
# Employer applicant-tracking systems: a link here IS the employer's posting.
ATS = (
    "myworkdayjobs.", "workday.com", "greenhouse.io", "lever.co", "ashbyhq.", "icims.", "smartrecruiters.",
    "jobvite.", "workable.", "taleo.", "successfactors.", "oraclecloud.", "paylocity.", "ultipro.",
    "bamboohr.", "jazzhr.", "applytojob.", "breezy.hr", "recruitee.", "teamtailor.", "rippling.",
    "adp.com", "eightfold.ai", "phenompeople.", "avature.", "pinpointhq.", "dayforcehcm.",
)


def _host_and_path(url: str) -> str:
    p = urlparse(url or "")
    return (p.netloc + p.path).lower()


REDIRECT_PARAMS = ("rx_url", "url", "u", "dest", "destination", "redirect", "redirect_url", "target")


def unwrap(url: str) -> str:
    """Follow tracking redirects that carry the real link in a query parameter (e.g. recruitics rx_url)."""
    for _ in range(3):
        qs = parse_qs(urlparse(url or "").query)
        inner = next((qs[k][0] for k in REDIRECT_PARAMS if k in qs and qs[k][0].startswith("http")), None)
        if not inner:
            break
        url = inner
    return url


def is_company_link(url: str) -> bool:
    if not url or not url.startswith("http"):
        return False
    hp = _host_and_path(url)
    return not any(a in hp for a in AGGREGATORS)


def _name_tokens(company: str) -> list[str]:
    stop = {"inc", "llc", "ltd", "co", "corp", "corporation", "company", "the", "and", "of", "group",
            "technologies", "technology", "labs", "health", "university"}
    return [t for t in re.findall(r"[a-z0-9]+", (company or "").lower()) if len(t) > 2 and t not in stop]


def pick_company_link(candidates: list[str], company: str) -> str:
    """Best employer link among candidates: on a careers system or the company's domain, else any non-board."""
    ok = [unwrap(u) for u in candidates if u]
    ok = [u for u in ok if is_company_link(u)]
    if not ok:
        return ""
    tokens = _name_tokens(company)

    def rank(u: str) -> int:
        host = urlparse(u).netloc.lower()
        if any(t in host for t in tokens):
            return 0
        if any(a in _host_and_path(u) for a in ATS):
            return 1
        return 2
    return min(ok, key=rank)
