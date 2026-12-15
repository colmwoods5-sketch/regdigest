"""Collect (daily) and digest (weekly) steps."""
from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path

from . import deliver
from .relevance import Profile, load_subscribers, tag
from .render import render
from .sources import Context, build_source
from .state import State
from .summarise import summarise_items

log = logging.getLogger(__name__)

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def collect(cfg: dict, state: State, today: date, only: list[str] | None = None) -> dict:
    """Check every source; store new relevant items as pending. Returns a run report."""
    profile = Profile.from_config(cfg.get("profile", {}))
    lookback_days = int(cfg["digest"].get("first_run_lookback_days", 45))
    ctx = Context(today=today, first_run=not state.initialised,
                  lookback_start=today - timedelta(days=lookback_days), profile=profile)
    report: dict = {"sources": {}, "new_items": 0}
    new_items = []

    for scfg in cfg.get("sources", []):
        if scfg.get("enabled", True) is False or (only and scfg["key"] not in only):
            continue
        src = build_source(scfg, ctx)
        sstate = state.source(src.key)
        url_for_status = src.url or scfg.get("status_url", "")
        try:
            candidates = src.fetch(sstate)
        except Exception as exc:
            msg = _short_error(exc)
            log.warning("%s failed: %s", src.name, msg)
            state.record_failure(src.key, src.name, url_for_status, today, msg)
            report["sources"][src.key] = {"ok": False, "error": msg}
            continue

        added = 0
        for item in candidates:
            if state.is_seen(item.id):
                continue
            state.mark_seen(item.id, today)
            if src.filter and not profile.matches(f"{item.title}\n{item.text}"):
                continue
            if ctx.first_run and item.date and item.date < ctx.lookback_start.isoformat():
                continue
            try:
                src.enrich(item)
            except Exception as exc:
                log.info("Could not enrich %s: %s", item.id, _short_error(exc))
            item.collected = today.isoformat()
            tag(item)
            new_items.append(item)
            added += 1
        state.record_ok(src.key, src.name, url_for_status, today, src.notes)
        report["sources"][src.key] = {"ok": True, "candidates": len(candidates), "new": added}

    summarise_items(new_items, cfg.get("summariser", {}), cfg.get("profile", {}).get("topic", "new regulation"))
    for item in new_items:
        state.add_pending(item)
    report["new_items"] = len(new_items)
    state.mark_initialised()
    state.prune(today)
    return report


def digest_due(cfg: dict, state: State, today: date) -> bool:
    day = str(cfg["digest"].get("weekday", "monday")).lower()
    if day == "daily":
        return state.last_digest != today.isoformat()
    return WEEKDAYS[today.weekday()] == day and state.last_digest != today.isoformat()


def make_digest(cfg: dict, state: State, subscribers_cfg: dict | None, today: date,
                send: bool = True) -> list[Path]:
    items = state.pending_items()
    subs = load_subscribers(subscribers_cfg)
    out_dir = Path(cfg["digest"].get("output_dir", "output")) / today.isoformat()
    period_start = state.last_digest
    written: list[Path] = []
    can_email = send and deliver.smtp_configured()
    for sub in subs:
        mine = [i for i in items if sub.wants(i)]
        subject, md, html = render(mine, sub, cfg, state.health(), today, period_start)
        md_path, html_path = deliver.write_files(out_dir, sub.slug, md, html)
        written += [md_path, html_path]
        if can_email and sub.email:
            try:
                deliver.send_email(sub.email, subject, md, html)
            except Exception as exc:
                log.error("Email to %s failed: %s", sub.email, _short_error(exc))
    state.clear_pending()
    state.set_last_digest(today)
    return written


def _short_error(exc: Exception) -> str:
    resp = getattr(exc, "response", None)
    if resp is not None and getattr(resp, "status_code", None):
        return f"HTTP {resp.status_code}"
    return f"{type(exc).__name__}: {exc}"[:200]
