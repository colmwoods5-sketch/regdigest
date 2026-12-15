from __future__ import annotations

from .base import Context, Source
from .eisb import EisbStatutoryInstruments
from .eurlex import EurLexRss
from .govuk import GovUkPages
from .oireachtas import OireachtasBills
from .page_watch import PageWatch
from .revenue import RevenueECustoms

SOURCE_TYPES: dict[str, type[Source]] = {
    "eurlex_rss": EurLexRss,
    "oireachtas": OireachtasBills,
    "eisb": EisbStatutoryInstruments,
    "revenue_ecustoms": RevenueECustoms,
    "govuk": GovUkPages,
    "page_watch": PageWatch,
}


def build_source(cfg: dict, ctx: Context) -> Source:
    try:
        cls = SOURCE_TYPES[cfg["type"]]
    except KeyError:
        raise ValueError(f"Unknown source type {cfg.get('type')!r} for {cfg.get('key')!r}. "
                         f"Known: {', '.join(SOURCE_TYPES)}") from None
    return cls(cfg, ctx)
