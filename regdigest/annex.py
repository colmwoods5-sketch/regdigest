"""Routing table: CN/HS code prefixes -> EUDR commodity.

This is used only to ROUTE news to the right subscribers (e.g. someone who
imports 9403 50 wooden bedroom furniture sees wood-related changes). It is a
simplified prefix table, NOT a scope determination. Whether a product is in
scope depends on the exact code and wording of Annex I to Regulation (EU)
2023/1115 as currently amended (incl. Delegated Regulation (EU) 2026/2102).
"""
from __future__ import annotations

import re

COMMODITY_PREFIXES: dict[str, list[str]] = {
    "cattle": ["0102", "0201", "0202", "020610", "020622", "020629", "160250",
               "4101", "4104", "4107"],
    "cocoa": ["1801", "1802", "1803", "1804", "1805", "1806"],
    "coffee": ["0901"],
    "oil palm": ["120710", "1511", "151321", "151329", "230660", "290545",
                 "291570", "291590", "291815", "291819", "3401", "3823"],
    "rubber": ["4001", "4005", "4006", "4007", "4008", "4010", "4011", "4012",
               "4013", "4015", "4016", "4017"],
    "soya": ["1201", "120810", "1507", "2304"],
    "wood": ["44", "47", "48", "49", "9401", "9403", "940610"],
}

COMMODITIES = list(COMMODITY_PREFIXES)

# Words that signal a commodity in free text. "forest" is deliberately absent:
# every EUDR text says "forest degradation".
COMMODITY_TERMS: dict[str, list[str]] = {
    "cattle": [r"\bcattle\b", r"\bbeef\b", r"\bbovine", r"\bleather\b", r"\bhides?\b"],
    "cocoa": [r"\bcocoa\b", r"\bchocolate"],
    "coffee": [r"\bcoffee\b"],
    "oil palm": [r"\bpalm oil\b", r"\boil palm\b", r"\bpalm kernel", r"\bpalm-based"],
    "rubber": [r"\brubber\b", r"\blatex\b", r"\btyres?\b", r"\btires?\b"],
    "soya": [r"\bsoya?\b", r"\bsoybeans?\b", r"\bsoyabeans?\b"],
    "wood": [r"\bwood(en)?\b", r"\btimber\b", r"\bfurniture\b", r"\bpaper\b",
             r"\bpulp\b", r"\bplywood\b", r"\bcharcoal\b", r"\blumber\b"],
}


def normalise_code(code: str) -> str:
    return re.sub(r"\D", "", str(code))


def format_code(digits: str) -> str:
    """'940350' -> '9403 50' (CN style grouping)."""
    if len(digits) <= 4:
        return digits
    rest = digits[4:]
    return digits[:4] + " " + " ".join(rest[i:i + 2] for i in range(0, len(rest), 2))


def commodity_for_code(code: str) -> str | None:
    digits = normalise_code(code)
    best: tuple[int, str] | None = None
    for commodity, prefixes in COMMODITY_PREFIXES.items():
        for p in prefixes:
            if digits.startswith(p) or (len(digits) >= 2 and p.startswith(digits)):
                score = min(len(p), len(digits))
                if best is None or score > best[0]:
                    best = (score, commodity)
    return best[1] if best else None


def codes_overlap(a: str, b: str) -> bool:
    da, db = normalise_code(a), normalise_code(b)
    return bool(da and db) and (da.startswith(db) or db.startswith(da))
