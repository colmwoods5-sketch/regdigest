"""Persistent JSON state: what has been seen, what is waiting for the next digest,
and how each source has been behaving."""
from __future__ import annotations

import json
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path

from .models import Item

SEEN_RETENTION_DAYS = 400


class State:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.data = {}
        self.data.setdefault("seen", {})
        self.data.setdefault("pending", [])
        self.data.setdefault("sources", {})
        self.data.setdefault("health", {})
        self.data.setdefault("outbox", [])   # digests written but not yet emailed

    # -- first run ---------------------------------------------------------
    @property
    def initialised(self) -> bool:
        return bool(self.data.get("initialised"))

    def mark_initialised(self) -> None:
        self.data["initialised"] = True

    # -- de-duplication ----------------------------------------------------
    def is_seen(self, item_id: str) -> bool:
        return item_id in self.data["seen"]

    def mark_seen(self, item_id: str, today: date) -> None:
        self.data["seen"][item_id] = today.isoformat()

    def prune(self, today: date) -> None:
        cutoff = (today - timedelta(days=SEEN_RETENTION_DAYS)).isoformat()
        self.data["seen"] = {k: v for k, v in self.data["seen"].items() if v >= cutoff}

    # -- pending items -----------------------------------------------------
    def add_pending(self, item: Item) -> None:
        self.data["pending"].append(item.to_dict())

    def pending_items(self) -> list[Item]:
        return [Item.from_dict(d) for d in self.data["pending"]]

    def clear_pending(self) -> None:
        self.data["pending"] = []

    # -- per-source private state & health ----------------------------------
    def source(self, key: str) -> dict:
        return self.data["sources"].setdefault(key, {})

    def restore_source(self, key: str, saved: dict) -> None:
        self.data["sources"][key] = saved

    def record_ok(self, key: str, name: str, url: str, today: date, notes: list[str]) -> None:
        h = self.data["health"].setdefault(key, {})
        h.update({"name": name, "url": url, "last_ok": today.isoformat(),
                  "consecutive_failures": 0, "notes": notes})
        h.pop("last_error", None)

    def record_failure(self, key: str, name: str, url: str, today: date, error: str) -> None:
        h = self.data["health"].setdefault(key, {})
        h.update({"name": name, "url": url, "last_error": error[:300],
                  "last_error_date": today.isoformat()})
        h["consecutive_failures"] = h.get("consecutive_failures", 0) + 1
        h.setdefault("notes", [])
        h["failed_days"] = sorted(set(h.get("failed_days", [])) | {today.isoformat()})

    def record_manual(self, key: str, today: date) -> None:
        self.data["health"].setdefault(key, {})["last_manual"] = today.isoformat()

    def health(self) -> dict:
        return self.data["health"]

    # -- digest bookkeeping --------------------------------------------------
    @property
    def last_digest(self) -> str | None:
        return self.data.get("last_digest")

    def set_last_digest(self, today: date) -> None:
        self.data["last_digest"] = today.isoformat()
        for h in self.data["health"].values():
            h.pop("failed_days", None)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1, ensure_ascii=False, sort_keys=True)
        os.replace(tmp, self.path)
