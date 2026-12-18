"""Company careers-site readers for the company watch: Workday, Oracle Recruiting Cloud, Eightfold,
BambooHR and Recruitee. All use the public JSON that the companies' own careers pages load, with no
login or key. Response shapes were checked live on 2026-12-17 (tests/live_fixtures/watch_sources.json).

Big employers (NVIDIA, J&J, ...) have thousands of openings, so keyword-search systems (Workday, Oracle,
Eightfold) are queried with WATCH_QUERIES and only titles that look relevant get their full text
fetched (`wanted(title)`), capped at `max_details` per company.
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone
from typing import Callable

import requests

from .. import http
from ..models import Job, parse_iso
from ..text import html_to_text

WATCH_QUERIES = ("machine learning", "computer vision", "deep learning", "artificial intelligence",
                 "AI", "data scientist", "imaging")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
WORKDAY_PAGE = 20  # Workday's maximum page size


class Client:
    """A browser-like session. Workday rate-limits bare API calls (HTTP 429) but serves the same JSON
    once the careers page has been opened in the session, so the readers 'visit' first. Polite: a short
    pause between calls and a backoff on 429."""

    def __init__(self, pause: float = 0.4):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept": "application/json", "Accept-Language": "en-US"})
        self.pause = pause

    def visit(self, url: str) -> None:
        try:
            self.s.get(url, headers={"Accept": "text/html"}, timeout=http.DEFAULT_TIMEOUT)
        except requests.RequestException:
            pass  # only a warm-up; the API call reports real problems

    def _call(self, method: str, url: str, **kw):
        for attempt in range(4):
            time.sleep(self.pause)
            try:
                r = self.s.request(method, url, timeout=http.DEFAULT_TIMEOUT, **kw)
            except (requests.ConnectionError, requests.Timeout) as exc:  # transient: retry
                if attempt == 3:
                    raise http.HTTPError(f"{type(exc).__name__} from {url}", url=url) from exc
                time.sleep(2 * (attempt + 1))
                continue
            except requests.RequestException as exc:
                raise http.HTTPError(f"{type(exc).__name__} from {url}", url=url) from exc
            if r.status_code != 429:
                break
            time.sleep(3 * (attempt + 1))
        if r.status_code >= 400:
            raise http.HTTPError(f"HTTP {r.status_code} from {url}", status=r.status_code, url=url)
        try:
            return r.json()
        except ValueError as exc:
            raise http.HTTPError(f"non-JSON response from {url}", url=url) from exc

    def get_json(self, url: str, params: dict | None = None, headers: dict | None = None):
        return self._call("GET", url, params=params, headers=headers)

    def post_json(self, url: str, body: dict, headers: dict | None = None):
        return self._call("POST", url, json=body, headers=headers)


def _ago(text: str | None, now: datetime | None = None) -> datetime | None:
    """Workday's 'Posted Today' / 'Posted Yesterday' / 'Posted 8 Days Ago' / 'Posted 30+ Days Ago'."""
    if not text:
        return None
    now = now or datetime.now(timezone.utc)
    t = text.lower()
    if "today" in t:
        return now
    if "yesterday" in t:
        return now - timedelta(days=1)
    m = re.search(r"(\d+)\+?\s*day", t)
    return now - timedelta(days=int(m.group(1))) if m else None


Wanted = Callable[[str], bool]


# ---------- Workday ----------

def parse_workday_detail(data: dict, company: str, base: str, site: str, now: datetime | None = None) -> Job:
    info = data.get("jobPostingInfo") or {}
    locs = [info.get("location"), *(info.get("additionalLocations") or [])]
    location = " / ".join(x for x in locs if x)
    country = (info.get("country") or {}).get("descriptor") or ""
    if country and country.lower() not in location.lower():
        location = f"{location} ({country})" if location else country
    url = info.get("externalUrl") or f"{base}/en-US/{site}/details/{info.get('jobPostingId', '')}"
    return Job(source="workday", title=(info.get("title") or "").strip(), company=company, url=url,
               description=html_to_text(info.get("jobDescription")), location=location,
               remote=True if "remote" in location.lower() else None,
               posted=parse_iso(info.get("startDate")) or _ago(info.get("postedOn"), now),
               company_url=url)


def fetch_workday(spec: str, company: str, wanted: Wanted, client: Client | None = None,
                  queries=WATCH_QUERIES, pages: int = 2, max_details: int = 40) -> list[Job]:
    """spec = 'tenant/wdN/site', e.g. 'tempus/5/Tempus_Careers'."""
    tenant, wd, site = spec.split("/")
    base = f"https://{tenant}.wd{wd}.myworkdayjobs.com"
    api = f"{base}/wday/cxs/{tenant}/{site}"
    client = client or Client()
    client.visit(f"{base}/en-US/{site}")
    headers = {"Origin": base, "Referer": f"{base}/en-US/{site}", "Content-Type": "application/json"}
    paths: dict[str, str] = {}
    for q in queries:
        for page in range(pages):
            data = client.post_json(f"{api}/jobs", {"appliedFacets": {}, "limit": WORKDAY_PAGE,
                                                    "offset": page * WORKDAY_PAGE, "searchText": q}, headers)
            postings = data.get("jobPostings") or []
            for p in postings:
                if p.get("externalPath") and wanted(p.get("title") or ""):
                    paths.setdefault(p["externalPath"], p.get("title") or "")
            if (page + 1) * WORKDAY_PAGE >= (data.get("total") or 0) or not postings:
                break
    jobs = []
    for path in list(paths)[:max_details]:
        jobs.append(parse_workday_detail(client.get_json(f"{api}{path}", headers=headers), company, base, site))
    return jobs


# ---------- Oracle Recruiting Cloud (Mayo Clinic, Stanford) ----------

def fetch_oracle(spec: str, company: str, wanted: Wanted, client: Client | None = None,
                 queries=WATCH_QUERIES, max_details: int = 40) -> list[Job]:
    """spec = 'host/siteNumber', e.g. 'careersearch.stanford.edu/CX_1'."""
    host, site = spec.split("/", 1)
    client = client or Client()
    api = f"https://{host}/hcmRestApi/resources/latest"
    reqs: dict[str, dict] = {}
    for q in queries:
        url = (f"{api}/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList"
               f"&finder=findReqs;siteNumber={site},limit=50,offset=0,keyword=\"{q}\",sortBy=POSTING_DATES_DESC")
        for item in client.get_json(url).get("items") or []:
            for r in item.get("requisitionList") or []:
                if r.get("Id") and wanted(r.get("Title") or ""):
                    reqs.setdefault(r["Id"], r)
    jobs = []
    for rid, r in list(reqs.items())[:max_details]:
        d = client.get_json(f"{api}/recruitingCEJobRequisitionDetails?expand=all&onlyData=true"
                            f"&finder=ById;Id=\"{rid}\",siteNumber={site}")
        jobs.append(parse_oracle(r, (d.get("items") or [{}])[0], company, host, site))
    return jobs


def parse_oracle(req: dict, detail: dict, company: str, host: str, site: str) -> Job:
    parts = [detail.get(k) for k in ("ExternalDescriptionStr", "ExternalResponsibilitiesStr",
                                     "ExternalQualificationsStr")]
    text = "\n\n".join(html_to_text(p) for p in parts if p) or req.get("ShortDescriptionStr") or ""
    url = f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{req.get('Id')}"
    workplace = (req.get("WorkplaceType") or "").lower()
    return Job(source="oracle", title=(req.get("Title") or "").strip(), company=company, url=url,
               description=text, location=req.get("PrimaryLocation") or "",
               remote=True if "remote" in workplace else None,
               posted=parse_iso(detail.get("ExternalPostedStartDate")) or parse_iso(req.get("PostedDate")),
               company_url=url)


# ---------- Eightfold (Microsoft) ----------

def fetch_eightfold(spec: str, company: str, wanted: Wanted, client: Client | None = None,
                    queries=WATCH_QUERIES, where: str = "United States", max_details: int = 40) -> list[Job]:
    """spec = 'host/domain', e.g. 'apply.careers.microsoft.com/microsoft.com'."""
    host, domain = spec.split("/", 1)
    client = client or Client()
    found: dict[int, dict] = {}
    for q in queries:
        data = client.get_json(f"https://{host}/api/pcsx/search",
                               params={"domain": domain, "query": q, "location": where, "start": 0})
        for p in (data.get("data") or {}).get("positions") or []:
            if p.get("id") and wanted(p.get("name") or ""):
                found.setdefault(p["id"], p)
    jobs = []
    for pid, p in list(found.items())[:max_details]:
        d = client.get_json(f"https://{host}/api/pcsx/position_details",
                            params={"position_id": pid, "domain": domain, "hl": "en"})
        jobs.append(parse_eightfold(p, d.get("data") or {}, company, host))
    return jobs


def parse_eightfold(pos: dict, detail: dict, company: str, host: str) -> Job:
    url = detail.get("publicUrl") or f"https://{host}{pos.get('positionUrl') or ''}"
    ts = detail.get("postedTs") or pos.get("postedTs")
    location = " / ".join(pos.get("standardizedLocations") or pos.get("locations") or [])
    return Job(source="eightfold", title=(pos.get("name") or "").strip(), company=company, url=url,
               description=html_to_text(detail.get("jobDescription")), location=location,
               remote=True if pos.get("workLocationOption") == "remote" else None,
               posted=datetime.fromtimestamp(ts, timezone.utc) if ts else None, company_url=url)


# ---------- BambooHR (Proscia, Indica Labs) ----------

def fetch_bamboohr(slug: str, company: str, wanted: Wanted, client: Client | None = None) -> list[Job]:
    client = client or Client()
    base = f"https://{slug}.bamboohr.com/careers"
    jobs = []
    for item in client.get_json(f"{base}/list").get("result") or []:
        if wanted(item.get("jobOpeningName") or ""):
            d = client.get_json(f"{base}/{item['id']}/detail")
            jobs.append(parse_bamboohr((d.get("result") or {}).get("jobOpening") or {}, company, base, item))
    return jobs


def parse_bamboohr(jo: dict, company: str, base: str, item: dict | None = None) -> Job:
    item = item or {}
    loc = jo.get("location") or item.get("location") or {}
    location = ", ".join(x for x in (loc.get("city"), loc.get("state"), loc.get("addressCountry")) if x)
    url = jo.get("jobOpeningShareUrl") or f"{base}/{item.get('id', '')}"
    return Job(source="bamboohr", title=(jo.get("jobOpeningName") or item.get("jobOpeningName") or "").strip(),
               company=company, url=url, description=html_to_text(jo.get("description")), location=location,
               remote=True if str(jo.get("locationType") or item.get("locationType")) == "1" else None,
               posted=parse_iso(jo.get("datePosted")), company_url=url)


# ---------- Recruitee (DeepHealth) ----------

def fetch_recruitee(slug: str, company: str, wanted: Wanted, client: Client | None = None) -> list[Job]:
    client = client or Client()
    data = client.get_json(f"https://{slug}.recruitee.com/api/offers/")
    return [j for j in parse_recruitee(data, company) if wanted(j.title)]


def parse_recruitee(data: dict, company: str) -> list[Job]:
    jobs = []
    for o in data.get("offers") or []:
        place = ", ".join(x for x in (o.get("city"), o.get("state_name"), o.get("country")) if x)
        text = "\n\n".join(html_to_text(o.get(k)) for k in ("description", "requirements") if o.get(k))
        url = o.get("careers_url") or ""
        published = (o.get("published_at") or "").replace(" UTC", "+00:00")
        jobs.append(Job(source="recruitee", title=(o.get("title") or "").strip(),
                        company=o.get("company_name") or company, url=url, description=text,
                        location=place or (o.get("location") or ""),
                        remote=bool(o.get("remote")) if o.get("remote") is not None else None,
                        posted=parse_iso(published), company_url=url))
    return jobs
