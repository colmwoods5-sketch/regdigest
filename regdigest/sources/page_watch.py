"""Watch a web page and report what text was added or removed since last time.

Catches the quiet guidance edits that never get a press release. The first run
only records a baseline.

Two things keep the noise down. Menus, buttons and loose fragments are ignored
when deciding whether a page changed. A rotating "Related stories" box can be
declared as a `news_section`: it is left out of the comparison, and each headline
in it that matches the niche keywords is reported once, as news.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime

from .. import http
from ..models import Item
from .base import Source, html_to_text

DEFAULT_IGNORE = [r"^last updated", r"^page last updated", r"cookie", r"^share this page",
                  r"^published on", r"^last update"]
MIN_LINE = 25   # shorter lines count as a change only if they contain a number (a date, a version)
_DATE = re.compile(r"^\d{1,2} [A-Z][a-z]+ \d{4}$")


class PageWatch(Source):
    default_group = "eu_guidance"
    default_filter = False

    def fetch(self, st: dict) -> list[Item]:
        return self.compare(http.get(self.url).text, st)

    def compare(self, html: str, st: dict) -> list[Item]:
        """Compare page HTML with the version in `st`, update `st`, return the changes."""
        text = html_to_text(html, self.cfg.get("selector"))
        lines, news = self._split(text.split("\n"))
        if not lines:
            raise ValueError("the page had no readable text")
        old = st.get("lines")
        known_news = st.get("news")
        st["lines"] = lines[:4000]
        st.pop("hash", None)
        m = re.search(r"Last update[d]?:?\s*([0-9]{1,2} \w+ [0-9]{4})", text, re.I)
        if m:
            st["page_last_updated"] = m.group(1)

        items = self._news_items(news, known_news, st)
        if old is None:
            self.notes.append("Baseline recorded; changes will be reported from the next run.")
            return items
        old, _ = self._split(old)  # versions stored before a setting changed get the same treatment
        old_set, new_set = {_norm(ln) for ln in old}, {_norm(ln) for ln in lines[:4000]}
        added = _unique(ln for ln in lines[:4000] if _norm(ln) not in old_set and _substantive(ln))
        removed = _unique(ln for ln in old if _norm(ln) not in new_set and _substantive(ln))
        if not added and not removed:
            return items
        parts = []
        if added:
            parts.append("Added or changed text:\n" + "\n".join(f"+ {ln}" for ln in added[:40]))
        if removed:
            parts.append("Removed text:\n" + "\n".join(f"- {ln}" for ln in removed[:20]))
        digest = hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]
        items.append(self.make_item(
            id=f"page:{self.url}|{digest}|{self.ctx.today.isoformat()}",
            title=f"{self.name}: page changed ({len(added)} lines added, {len(removed)} removed)",
            url=self.url, date=self.ctx.today.isoformat(), kind="Page change",
            text="\n\n".join(parts),
        ))
        return items

    def _split(self, lines: list[str]) -> tuple[list[str], list[str]]:
        """Separate the page's own text from its news boxes, dropping ignored lines."""
        ignore = [re.compile(p, re.I) for p in DEFAULT_IGNORE + list(self.cfg.get("ignore", []))]
        news: list[str] = []
        for sec in self.cfg.get("news_sections", []) or []:
            try:
                start = lines.index(sec["from"])
                end = lines.index(sec["to"], start)
            except ValueError:
                continue  # box absent, or its end moved: compare everything rather than guess
            news += lines[start + 1:end]
            lines = lines[:start] + lines[end + 1:]
        return [ln for ln in lines if not any(p.search(ln) for p in ignore)], news

    def _news_items(self, news: list[str], known: list[str] | None, st: dict) -> list[Item]:
        if not self.cfg.get("news_sections"):
            return []
        found = {}
        for i, ln in enumerate(news):
            if self.ctx.profile.matches(ln):
                found[ln] = news[i - 1] if i and _DATE.match(news[i - 1]) else None
        if not news:
            return []
        st["news"] = sorted(set(known or []) | set(found))[-200:]
        if known is None:
            return []  # first look: these headlines were already there
        return [self.make_item(
            id=f"news:{self.url}|{title}", title=title, url=self.url, date=_iso(when) or self.ctx.today.isoformat(),
            kind="News", text=f"News story listed on the {self.name}.") for title, when in found.items() if title not in known]


def _iso(when: str | None) -> str | None:
    try:
        return datetime.strptime(when or "", "%d %B %Y").date().isoformat()
    except ValueError:
        return None


def _norm(line: str) -> str:
    return re.sub(r"\W+", " ", line).strip().casefold()


def _substantive(line: str) -> bool:
    return len(_norm(line)) >= MIN_LINE or bool(re.search(r"\d", line))


def _unique(lines) -> list[str]:
    return list({_norm(ln): ln for ln in lines}.values())
