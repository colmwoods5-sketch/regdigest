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
    "cattle": ["0102", "0201", "0202", "020610", "020621", "020622", "020629", "160250"],
    "cocoa": ["1801", "1802", "1803", "1804", "1805", "1806"],
    "coffee": ["0901", "210111"],
    "oil palm": ["120710", "1511", "151321", "151329", "151620", "1518", "1520", "230660",
                 "290516", "290517", "290519", "290545", "291539", "291570", "291590", "291615",
                 "29161910", "292119", "292390", "292419", "340111", "340120",
                 "382311", "382312", "382319", "382370", "382499", "390729"],
    "rubber": ["4001", "4005", "4006", "4007", "4008", "4011", "40129030", "4013", "4015", "4017"],
    "soya": ["120190", "120810", "1507", "2304"],
    "wood": ["44", "47", "48", "940131", "940141", "940161", "940169", "940180", "940191",
             "940330", "940340", "940350", "940360", "940391", "940610"],
}

# Added to Annex I by Delegated Regulation (EU) 2026/2102, but only from this date.
ADDED_FROM = "2027-12-30"
ADDED_PREFIXES = ["020621", "210111", "151620", "1518", "1520", "290516", "290517", "290519",
                  "291539", "291615", "29161910", "292119", "292390", "292419", "340111",
                  "340120", "382499", "390729"]

# Taken out of Annex I, and by which act. Only consulted when a code matches nothing above, so
# "9401" can mean "every seat except the wooden ones that stayed in".
_DA = "Delegated Regulation (EU) 2026/2102"
REMOVED_PREFIXES: dict[str, str] = {
    "4101": _DA, "4104": _DA, "4107": _DA, "4010": _DA, "4016": _DA, "4012": _DA,
    "120110": _DA, "9401": _DA,
    "49": "Regulation (EU) 2025/2650",
}

COMMODITIES = list(COMMODITY_PREFIXES)

# Words that signal a commodity in free text. "forest" is deliberately absent:
# every EUDR text says "forest degradation".
COMMODITY_TERMS: dict[str, list[str]] = {
    "cattle": [r"\bcattle\b", r"\bbeef\b", r"\bbovine"],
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


def removed_by(code: str) -> str | None:
    """The act that took this code out of Annex I, or None."""
    digits = normalise_code(code)
    if not digits or commodity_for_code(digits):
        return None
    return next((act for p, act in REMOVED_PREFIXES.items() if digits.startswith(p)), None)


def not_yet_in_force(code: str) -> bool:
    """True if this code is only covered from ADDED_FROM."""
    digits = normalise_code(code)
    return any(digits.startswith(p) or (len(digits) >= 4 and p.startswith(digits))
               for p in ADDED_PREFIXES) and not any(
        digits.startswith(p) or p.startswith(digits)
        for prefixes in COMMODITY_PREFIXES.values() for p in prefixes if p not in ADDED_PREFIXES)


def codes_overlap(a: str, b: str) -> bool:
    da, db = normalise_code(a), normalise_code(b)
    return bool(da and db) and (da.startswith(db) or db.startswith(da))
