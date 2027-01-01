from __future__ import annotations

from dataclasses import asdict, dataclass, field

GROUP_LABELS = {
    "eu_law": "EU legislation (EUR-Lex)",
    "eu_guidance": "European Commission guidance",
    "ie_legislation": "Irish legislation",
    "ie_authorities": "Irish authorities",
    "ni_uk": "Northern Ireland & UK",
    "other": "Other",
}
GROUP_ORDER = list(GROUP_LABELS)

NEEDS_CHECK = "Needs a manual check"   # item kind that skips the keyword filter


@dataclass
class Item:
    id: str                 # stable unique id, used for de-duplication
    source: str             # source key from config
    source_name: str        # human-readable source name
    group: str              # one of GROUP_LABELS
    title: str
    url: str
    date: str | None = None  # ISO date (YYYY-MM-DD) if known
    kind: str = ""          # e.g. "Act", "Bill stage", "Page change"
    text: str = ""          # source text used for matching / summarising
    summary: str = ""       # short plain-English summary
    summary_by_ai: bool = False
    commodities: list[str] = field(default_factory=list)
    cn_codes: list[str] = field(default_factory=list)
    collected: str = ""     # ISO date the bot first saw it

    def to_dict(self) -> dict:
        d = asdict(self)
        d["text"] = d["text"][:4000]  # keep state file small
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Item":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)
