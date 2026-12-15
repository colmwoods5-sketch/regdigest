"""Keyword matching for the niche, commodity / CN-code tagging, subscriber routing."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import annex
from .models import Item

# A code is only read as a CN/HS code when introduced by one of these cues,
# so years and paragraph numbers are not mistaken for product codes.
_ONE_CODE = r"\d{4}(?:[ .]?\d{2}){0,3}"
_CODE_RE = re.compile(
    r"(?:\bex\s+|\bCN\s*(?:codes?)?\s*|\bHS\s*(?:codes?)?\s*|\b(?:sub)?headings?\s+(?:No\.?\s*)?"
    r"|\bentry\s+[‘'\"“]\s*|\bentries\s+[‘'\"“]\s*)"
    rf"({_ONE_CODE}(?:\s*(?:,|\band\b|\bor\b)\s*(?:ex\s+)?{_ONE_CODE})*)\b",
    re.IGNORECASE,
)
_SPLIT_CODES = re.compile(rf"{_ONE_CODE}")

# If a text names this many commodities it is a general EUDR text, not
# commodity-specific (most EUDR documents list all seven).
GENERAL_THRESHOLD = 5


@dataclass
class Profile:
    name: str
    keywords: list[str]
    exclude: list[str] = field(default_factory=list)

    @classmethod
    def from_config(cls, cfg: dict) -> "Profile":
        return cls(
            name=cfg.get("name", "niche"),
            keywords=list(cfg.get("keywords", [])),
            exclude=list(cfg.get("exclude", [])),
        )

    def matches(self, text: str) -> bool:
        low = text.lower()
        if any(x.lower() in low for x in self.exclude):
            return False
        for kw in self.keywords:
            k = kw.lower()
            if re.fullmatch(r"[a-z]+", k):  # plain word: match on word boundary
                if re.search(rf"\b{re.escape(k)}", low):
                    return True
            elif k in low:
                return True
        return False


def find_codes(text: str) -> list[str]:
    found: list[str] = []
    for m in _CODE_RE.finditer(text):
        for code in _SPLIT_CODES.findall(m.group(1)):
            digits = annex.normalise_code(code)
            if annex.commodity_for_code(digits) and digits not in found:
                found.append(digits)
    return found


# Phrases that name a law or a generic class rather than a commodity.
_NOT_A_COMMODITY = re.compile(r"(?:eu|european)?\s*timber regulation|\beutr\b", re.I)
_GENERAL_MARKERS = ("forest risk commodit", "relevant commodities", "all commodities",
                    "seven commodities", "all relevant products")


def find_commodities(text: str) -> list[str]:
    low = _NOT_A_COMMODITY.sub(" ", text.lower())
    if any(m in low for m in _GENERAL_MARKERS):
        return []
    hits = [c for c, pats in annex.COMMODITY_TERMS.items()
            if any(re.search(p, low) for p in pats)]
    return [] if len(hits) >= GENERAL_THRESHOLD else hits


def tag(item: Item) -> Item:
    text = f"{item.title}\n{item.text}"
    codes = find_codes(text)
    commodities = find_commodities(text)
    for code in codes:
        c = annex.commodity_for_code(code)
        if c and c not in commodities:
            commodities.append(c)
    if len(commodities) >= GENERAL_THRESHOLD:
        commodities = []
    item.cn_codes = [annex.format_code(c) for c in codes][:120]
    item.commodities = commodities
    return item


@dataclass
class Subscriber:
    name: str
    slug: str
    email: str = ""
    cn_codes: list[str] = field(default_factory=list)

    @property
    def commodities(self) -> list[str]:
        out: list[str] = []
        for code in self.cn_codes:
            c = annex.commodity_for_code(code)
            if c and c not in out:
                out.append(c)
        return out

    @property
    def personalised(self) -> bool:
        return bool(self.cn_codes)

    def code_hits(self, item: Item) -> list[str]:
        return [mine for mine in self.cn_codes
                if any(annex.codes_overlap(mine, theirs) for theirs in item.cn_codes)]

    def wants(self, item: Item) -> bool:
        if not self.personalised or not item.commodities:
            return True  # general items go to everyone
        return bool(set(item.commodities) & set(self.commodities)) or bool(self.code_hits(item))


def load_subscribers(cfg: dict | None) -> list[Subscriber]:
    subs = []
    for s in (cfg or {}).get("subscribers", []) or []:
        name = s.get("name") or s.get("slug") or "Subscriber"
        slug = s.get("slug") or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        subs.append(Subscriber(name=name, slug=slug, email=s.get("email") or "",
                               cn_codes=[str(c) for c in s.get("cn_codes", []) or []]))
    if not subs:
        subs.append(Subscriber(name="All items", slug="all"))
    return subs
