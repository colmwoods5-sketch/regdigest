import json
from pathlib import Path

import pytest
import requests

FIX = Path(__file__).parent / "fixtures"


class FakeResponse:
    def __init__(self, body: bytes, status: int = 200):
        self.content = body
        self.status_code = status

    @property
    def text(self):
        return self.content.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.content)

    def raise_for_status(self):
        if self.status_code >= 400:
            err = requests.HTTPError(f"HTTP {self.status_code}")
            err.response = self
            raise err


class FakeWeb:
    """Routes URLs (by substring) to fixture files or inline bodies."""

    def __init__(self):
        self.routes: dict[str, tuple[bytes, int]] = {}
        self.calls: list[str] = []

    def set(self, url_part: str, body, status: int = 200):
        if isinstance(body, str):
            body = body.encode()
        self.routes[url_part] = (body, status)

    def file(self, url_part: str, name: str):
        self.set(url_part, (FIX / name).read_bytes())

    def get(self, url, timeout=30, retries=2, **kw):
        self.calls.append(url)
        for part, (body, status) in self.routes.items():
            if part in url:
                resp = FakeResponse(body, status)
                resp.raise_for_status()
                return resp
        raise requests.ConnectionError(f"no fake route for {url}")


@pytest.fixture
def web(monkeypatch):
    fw = FakeWeb()
    from regdigest import http
    monkeypatch.setattr(http, "get", fw.get)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return fw


@pytest.fixture
def cfg(tmp_path):
    return {
        "digest": {"title": "Test Digest", "weekday": "monday", "first_run_lookback_days": 120,
                   "output_dir": str(tmp_path / "out"), "state_file": str(tmp_path / "state.json")},
        "profile": {"name": "eudr", "topic": "the EUDR",
                    "keywords": ["2023/1115", "deforestation", "EUDR"],
                    "key_dates": [{"date": "2026-12-30", "label": "EUDR applies"}]},
        "summariser": {"enabled": "auto"},
        "sources": [
            {"key": "eurlex", "type": "eurlex_rss", "name": "EUR-Lex OJ L", "group": "eu_law",
             "url": "https://eur-lex.europa.eu/EN/display-feed.rss?rssId=222"},
            {"key": "oir", "type": "oireachtas", "name": "Oireachtas", "group": "ie_legislation",
             "expect": ["Deforestation"]},
            {"key": "eisb", "type": "eisb", "name": "eISB", "group": "ie_legislation"},
            {"key": "rev", "type": "revenue_ecustoms", "name": "Revenue", "group": "ie_authorities",
             "url": "https://www.revenue.ie/en/customs/index.aspx"},
            {"key": "gov", "type": "govuk", "name": "GOV.UK", "group": "ni_uk",
             "paths": ["/guidance/moving-exporting-or-placing-deforestation-free-products-on-the-market-in-northern-ireland"]},
            {"key": "page", "type": "page_watch", "name": "Commission page", "group": "eu_guidance",
             "url": "https://example.test/eudr"},
        ],
    }


@pytest.fixture
def standard_routes(web):
    web.file("rssId=222", "eurlex_feed.xml")
    web.file("TXT/HTML/?uri=CELEX:32026R2102", "act_2102.html")
    web.set("TXT/HTML/", "<html><body><main><p>Unrelated act text.</p></main></body></html>")
    web.file("api.oireachtas.ie", "oireachtas_without.json")
    web.file("irishstatutebook.ie/eli/", "eisb.html")
    web.file("revenue.ie/en/customs/index.aspx", "revenue_index.html")
    web.file("ecustoms-notification-30-2026.pdf", "revenue_n30.pdf")
    web.file("gov.uk/api/content", "govuk.json")
    web.set("example.test/eudr", "<html><body><main><p>Guidance on EUDR.</p>"
                                 "<p>Last updated: 1 December 2026</p></main></body></html>")
    return web
