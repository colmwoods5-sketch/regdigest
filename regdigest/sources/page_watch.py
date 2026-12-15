"""Watch a web page and report what text was added or removed since last time.

Catches the quiet guidance edits that never get a press release. The first run
only records a baseline.
"""
from __future__ import annotations

import hashlib
import re

from .. import http
from ..models import Item
from .base import Source, html_to_text

DEFAULT_IGNORE = [r"^last updated", r"^page last updated", r"cookie", r"^share this page",
                  r"^published on", r"^last update"]


class PageWatch(Source):
    default_group = "eu_guidance"
    default_filter = False

    def fetch(self, st: dict) -> list[Item]:
        resp = http.get(self.url)
        text = html_to_text(resp.text, self.cfg.get("selector"))
        ignore = [re.compile(p, re.I) for p in DEFAULT_IGNORE + list(self.cfg.get("ignore", []))]
        lines = [ln for ln in text.split("\n") if not any(p.search(ln) for p in ignore)]
        digest = hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]

        old_lines = st.get("lines")
        old_hash = st.get("hash")
        st["hash"], st["lines"] = digest, lines[:4000]
        m = re.search(r"Last update[d]?:?\s*([0-9]{1,2} \w+ [0-9]{4})", text, re.I)
        if m:
            st["page_last_updated"] = m.group(1)

        if old_lines is None:
            self.notes.append("Baseline recorded; changes will be reported from the next run.")
            return []
        if digest == old_hash:
            return []

        old_set, new_set = set(old_lines), set(lines)
        added = [ln for ln in lines if ln not in old_set]
        removed = [ln for ln in old_lines if ln not in new_set]
        if not added and not removed:
            return []
        parts = []
        if added:
            parts.append("Added or changed text:\n" + "\n".join(f"+ {ln}" for ln in added[:40]))
        if removed:
            parts.append("Removed text:\n" + "\n".join(f"- {ln}" for ln in removed[:20]))
        return [self.make_item(
            id=f"page:{self.url}|{digest}",
            title=f"{self.name}: page changed ({len(added)} lines added, {len(removed)} removed)",
            url=self.url, date=self.ctx.today.isoformat(), kind="Page change",
            text="\n\n".join(parts),
        )]
