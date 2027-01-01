"""Keyword matching for the niche, commodity / CN-code tagging, subscriber routing."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import date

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
            if (annex.commodity_for_code(digits) or annex.removed_by(digits)) and digits not in found:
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


# "Who should read: All importers, exporters ..." means everyone, whatever examples follow.
_FOR_EVERYONE = re.compile(r"\ball\s+(?:economic\s+)?(?:importers|exporters|operators|traders|declarants"
                           r"|businesses|companies|undertakings)\b", re.I)
SHORT_TEXT = 400      # in a text this short, one mention is the subject
MIN_MENTIONS = 3      # in a longer one, fewer mentions than this is probably an example


def item_commodities(title: str, text: str, codes: list[str]) -> list[str]:
    """Which commodities an item is *about*; [] means it concerns all of them.

    Hiding a relevant item is worse than showing an irrelevant one, so anything
    doubtful is treated as general.
    """
    whole = f"{title}\n{text}"
    from_title = find_commodities(title)
    low = _NOT_A_COMMODITY.sub(" ", whole.lower())
    if any(m in low for m in _GENERAL_MARKERS):
        return []
    if _FOR_EVERYONE.search(whole) and not from_title:
        return []
    mentions = {c: sum(len(re.findall(p, low)) for p in pats) for c, pats in annex.COMMODITY_TERMS.items()}
    for code in codes:
        c = annex.commodity_for_code(code)
        if c:
            mentions[c] += 1
    named = [c for c, n in mentions.items() if n]
    if len(named) >= GENERAL_THRESHOLD:
        return []
    need = 1 if len(whole) <= SHORT_TEXT else MIN_MENTIONS
    return [c for c in named if c in from_title or mentions[c] >= need]


def tag(item: Item) -> Item:
    codes = find_codes(f"{item.title}\n{item.text}")
    commodities = item_commodities(item.title, item.text, codes)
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

    @property
    def unknown_codes(self) -> list[str]:
        """Codes that were never in Annex I as far as the routing table knows."""
        return [c for c in self.cn_codes if not annex.commodity_for_code(c) and not annex.removed_by(c)]

    def code_notes(self, today: date) -> list[str]:
        notes = []
        for c in self.cn_codes:
            act = annex.removed_by(c)
            if act:
                notes.append(f"{c} appears to have been taken out of the EUDR product list by {act}.")
            elif annex.not_yet_in_force(c) and today.isoformat() < annex.ADDED_FROM:
                notes.append(f"{c} is only covered from {date.fromisoformat(annex.ADDED_FROM):%d %b %Y}.")
        if self.unknown_codes:
            notes.append(f"{', '.join(self.unknown_codes)} is not in the bot's EUDR product list, "
                         "so nothing has been filtered out of this digest.")
        return notes

    def code_hits(self, item: Item) -> list[str]:
        return [mine for mine in self.cn_codes
                if any(annex.codes_overlap(mine, theirs) for theirs in item.cn_codes)]

    def wants(self, item: Item) -> bool:
        if not self.personalised or not item.commodities or self.unknown_codes:
            return True  # general items go to everyone; so does everything if a code is unknown
        return bool(set(item.commodities) & set(self.commodities)) or bool(self.code_hits(item))


def emails_from_env() -> dict[str, str]:
    """SUBSCRIBER_EMAILS='{"furniture-bedding": "a@b.ie"}' keeps addresses out of the repo."""
    raw = (os.environ.get("SUBSCRIBER_EMAILS") or "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if not isinstance(data, dict):  # never echo the value: run logs can be public
        raise ValueError('SUBSCRIBER_EMAILS must be JSON like {"slug": "address"}')
    return {str(k): str(v) for k, v in data.items()}


def load_subscribers(cfg: dict | None) -> list[Subscriber]:
    subs = []
    emails = emails_from_env()
    for s in (cfg or {}).get("subscribers", []) or []:
        name = s.get("name") or s.get("slug") or "Subscriber"
        slug = s.get("slug") or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        subs.append(Subscriber(name=name, slug=slug, email=emails.get(slug) or s.get("email") or "",
                               cn_codes=[str(c) for c in s.get("cn_codes", []) or []]))
    if not subs:
        subs.append(Subscriber(name="All items", slug="all"))
    return subs
