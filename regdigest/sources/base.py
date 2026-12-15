from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from bs4 import BeautifulSoup

from ..models import Item
from ..relevance import Profile


@dataclass
class Context:
    today: date
    first_run: bool
    lookback_start: date
    profile: Profile


class Source:
    """A monitored source. Subclasses implement fetch().

    fetch(st) returns candidate Items. `st` is this source's private, persisted
    dict. The collector handles de-duplication, keyword filtering (when
    `filter` is on), first-run lookback, tagging and summarising.
    """

    default_filter = True   # apply the niche keyword filter to this source's items?
    default_group = "other"

    def __init__(self, cfg: dict, ctx: Context):
        self.cfg = cfg
        self.ctx = ctx
        self.key = cfg["key"]
        self.name = cfg.get("name", self.key)
        self.group = cfg.get("group", self.default_group)
        self.url = cfg.get("url", "")
        self.filter = cfg.get("filter", self.default_filter)
        self.notes: list[str] = []   # status lines shown in the digest's monitoring section

    def fetch(self, st: dict) -> list[Item]:
        raise NotImplementedError

    def enrich(self, item: Item) -> None:
        """Optionally fetch more text for an item that passed the filter."""

    def make_item(self, **kw) -> Item:
        kw.setdefault("source", self.key)
        kw.setdefault("source_name", self.name)
        kw.setdefault("group", self.group)
        return Item(**kw)


def html_to_text(html: str, selector: str | None = None) -> str:
    soup = BeautifulSoup(html, "html.parser")
    root = None
    if selector:
        root = soup.select_one(selector)
    if root is None:
        root = soup.find("main") or soup.body or soup
    for tag in root(["script", "style", "nav", "noscript", "header", "footer", "form", "svg"]):
        tag.decompose()
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in root.get_text("\n").split("\n")]
    return "\n".join(ln for ln in lines if len(ln) > 2)


def clean_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()
