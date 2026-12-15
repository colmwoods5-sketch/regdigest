"""EUR-Lex predefined RSS feeds (Official Journal L / C, Commission proposals...).

Each feed holds only the latest ~100 documents (about a week for the OJ L
series), so the bot should collect at least every few days.
"""
from __future__ import annotations

import re
from datetime import date

import feedparser

from .. import http
from ..models import Item
from .base import Source, clean_ws, html_to_text

_CELEX_RE = re.compile(r"CELEX:([0-9A-Z()]+)")


class EurLexRss(Source):
    default_group = "eu_law"

    def fetch(self, st: dict) -> list[Item]:
        resp = http.get(self.url)
        feed = feedparser.parse(resp.content)
        items = []
        for e in feed.entries:
            raw_title = clean_ws(e.get("title", ""))
            m = _CELEX_RE.search(raw_title) or _CELEX_RE.search(e.get("link", ""))
            celex = m.group(1) if m else None
            title = re.sub(r"^CELEX:[^:]+:\s*", "", raw_title)
            d = None
            if e.get("published_parsed"):
                p = e.published_parsed
                d = date(p.tm_year, p.tm_mon, p.tm_mday).isoformat()
            url = (f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}"
                   if celex else e.get("link", ""))
            items.append(self.make_item(
                id=f"eurlex:{celex or e.get('link')}",
                title=title, url=url, date=d, kind=_kind(celex),
                text=clean_ws(e.get("summary", "")),
            ))
        return items

    def enrich(self, item: Item) -> None:
        celex = item.id.split(":", 1)[1]
        if not celex or celex.startswith("http"):
            return
        resp = http.get(f"https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:{celex}")
        text = html_to_text(resp.text)
        if text:
            item.text = text[:80000]  # full text for tagging; state keeps a shorter copy


def _kind(celex: str | None) -> str:
    if not celex:
        return "EU document"
    if celex.startswith("5") and "PC" in celex:
        return "Commission proposal"
    if celex.startswith("5"):
        return "EU notice / preparatory document"
    letter = celex[5:6]
    return {"R": "EU regulation", "L": "EU directive", "D": "EU decision"}.get(letter, "EU act")
