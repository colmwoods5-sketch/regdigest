"""Plain-English summaries.

If ANTHROPIC_API_KEY is set (and the summariser is enabled), each new item is
summarised by Claude from the source text only. Otherwise a short extract of
the source text is used. Every item always links to its primary source.
"""
from __future__ import annotations

import logging
import os
import re

import requests

from .models import Item

log = logging.getLogger(__name__)

API_URL = "https://api.anthropic.com/v1/messages"

PROMPT = """You write one entry in a weekly regulatory-change digest for businesses in Ireland \
and Northern Ireland affected by {topic}.

Using ONLY the source text below, write 2 or 3 short sentences in plain English:
1. what has changed or been published, and
2. who it affects (e.g. importers of wood products, coffee roasters, micro and small operators).
If the text does not say something, do not guess or add outside knowledge. Do not give legal \
advice or recommendations. Do not repeat the title. No preamble, no bullet points.

Source: {source}
Title: {title}
Source text:
{text}"""


def enabled(cfg: dict) -> bool:
    setting = str(cfg.get("enabled", "auto")).lower()
    if setting in ("false", "off", "no"):
        return False
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


# Sentences that carry the actual rule.
_DUTY = re.compile(r"\b(must|mandatory|required?|requires|shall|rejected|prohibited|may not|cannot|only be)\b", re.I)
_WHEN = re.compile(r"\b(from|by|until|before|on)\s+(the\s+)?\d{1,2}(st|nd|rd|th)?\s+[A-Z][a-z]+(\s+\d{4})?")


def key_sentences(text: str, limit: int) -> str:
    """Pick the sentences that state duties and dates, in their original order."""
    text = re.sub(r"(\d)\s+(st|nd|rd|th)\b", r"\1\2", re.sub(r"\s+", " ", text)).strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-Z])", text)]
    scored = []
    for n, s in enumerate(sentences):
        if s.startswith("Who should read:"):
            score = 9
        elif not 40 <= len(s) <= 450:
            continue
        else:
            score = 3 * bool(_DUTY.search(s)) + 2 * bool(_WHEN.search(s))
        if score:
            scored.append((-score, n, s))
    chosen, used = [], 0
    for _, n, s in sorted(scored):
        if used + len(s) + 1 <= limit:
            chosen.append((n, s))
            used += len(s) + 1
    return " ".join(s for _, s in sorted(chosen))


def fallback_summary(item: Item, limit: int = 420) -> str:
    text = item.text.strip()
    if not text:
        return ""
    if item.kind in ("Page change", "Guidance update"):
        snippet = text
        limit = max(limit, 900)
    elif item.kind == "Revenue notification" and len(text) > limit:
        limit = 800
        snippet = key_sentences(text, limit) or text
    else:
        # skip boilerplate headers and start at the first sentence-like line
        lines = [ln.strip() for ln in text.split("\n") if len(ln.strip()) > 40]
        snippet = " ".join(lines) if lines else text
        # drop the formal citation sentence that opens many acts and notices
        sentences = re.split(r"(?<=[.;])\s+(?=[A-Z])", snippet)
        kept = [s for s in sentences if not re.match(r"(Commission |Council )?(Delegated |Implementing )?"
                                                       r"Regulation \(EU\) \d{4}/\d+ of the", s)]
        snippet = " ".join(kept) or snippet
    snippet = re.sub(r"[ \t]+", " ", snippet).strip()
    return snippet if len(snippet) <= limit else snippet[:limit].rsplit(" ", 1)[0] + " …"


def summarise_items(items: list[Item], cfg: dict, topic: str) -> None:
    use_ai = enabled(cfg)
    budget = int(cfg.get("max_items", 40))
    for item in items:
        if item.summary:
            continue
        if use_ai and budget > 0:
            budget -= 1
            try:
                item.summary = _claude(item, cfg, topic)
                item.summary_by_ai = True
                continue
            except Exception as exc:  # never let summarising break collection
                log.warning("AI summary failed for %s: %s", item.id, exc)
        item.summary = fallback_summary(item)


def _claude(item: Item, cfg: dict, topic: str) -> str:
    resp = requests.post(
        API_URL,
        headers={
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": cfg.get("model", "claude-haiku-5-5"),
            "max_tokens": 300,
            "messages": [{"role": "user", "content": PROMPT.format(
                topic=topic, source=item.source_name, title=item.title,
                text=item.text[:8000] or "(no text available beyond the title)")}],
        },
        timeout=60,
    )
    resp.raise_for_status()
    blocks = resp.json().get("content", [])
    text = " ".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
    if not text:
        raise ValueError("empty response")
    return text
