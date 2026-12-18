"""Shared HTTP session with polite retries and backoff."""

from __future__ import annotations

import re
import threading
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

USER_AGENT = "dino-job-search/0.1 (personal on-demand job search CLI)"
DEFAULT_TIMEOUT = 25

_session: requests.Session | None = None
_lock = threading.Lock()


class HTTPError(Exception):
    def __init__(self, message: str, status: int | None = None, url: str | None = None):
        super().__init__(message)
        self.status = status
        self.url = url


def _redact(text: str) -> str:
    """Never let an API key leak into an error message."""
    return re.sub(r"((?:api_key|key|token)=)[^&\s'\"]+", r"\1***", text, flags=re.I)


def session() -> requests.Session:
    global _session
    with _lock:
        if _session is None:
            retry = Retry(
                total=3,
                connect=3,
                read=3,
                backoff_factor=1.0,
                status_forcelist=(429, 500, 502, 503, 504),
                allowed_methods=frozenset({"GET"}),
                respect_retry_after_header=True,
                raise_on_status=False,
            )
            adapter = HTTPAdapter(max_retries=retry, pool_connections=16, pool_maxsize=16)
            s = requests.Session()
            s.mount("https://", adapter)
            s.mount("http://", adapter)
            s.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
            _session = s
        return _session


def get_json(url: str, params: dict | None = None, headers: dict | None = None,
             timeout: float = DEFAULT_TIMEOUT):
    """GET a URL and return parsed JSON. Raises HTTPError on network, status or JSON problems."""
    host = urlparse(url).netloc
    try:
        resp = session().get(url, params=params, headers=headers, timeout=timeout)
    except requests.RequestException as exc:
        raise HTTPError(_redact(f"{type(exc).__name__} contacting {host}: {exc}"), url=url) from exc
    if resp.status_code >= 400:
        raise HTTPError(f"HTTP {resp.status_code} from {host}", status=resp.status_code, url=url)
    try:
        return resp.json()
    except ValueError as exc:
        raise HTTPError(f"Response from {host} was not JSON", status=resp.status_code, url=url) from exc
