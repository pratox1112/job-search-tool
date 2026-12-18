import pytest
import requests

from dinojobs import http


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests stay offline: any get_json a test hasn't replaced fails loudly."""
    def refuse(url, *a, **k):
        raise AssertionError(f"test tried to reach the network: {url}")
    monkeypatch.setattr(http, "get_json", refuse)
    monkeypatch.setattr(requests.Session, "request", lambda self, method, url, *a, **k: refuse(url))
    for name in ("SERPAPI_API_KEY", "SERPAPI_KEY", "RAPIDAPI_KEY", "JSEARCH_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def fake_api(monkeypatch):
    """Route get_json by URL substring: fake_api({"greenhouse": payload, ...}). Records calls."""
    calls = []

    def install(routes: dict):
        def fake(url, params=None, headers=None, timeout=None):
            calls.append((url, params or {}, headers or {}))
            for key, value in routes.items():
                if key in url:
                    if isinstance(value, Exception):
                        raise value
                    return value(url, params) if callable(value) else value
            raise http.HTTPError(f"HTTP 404 from {url}", status=404, url=url)
        monkeypatch.setattr(http, "get_json", fake)
        return calls

    return install
