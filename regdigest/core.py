"""Collect (daily) and digest (weekly) steps."""
from __future__ import annotations

import copy
import logging
import os
from datetime import date, timedelta
from pathlib import Path

from . import deliver
from .models import NEEDS_CHECK
from .relevance import Profile, load_subscribers, tag
from .render import render
from .sources import Context, build_source
from .state import State
from .summarise import summarise_items

log = logging.getLogger(__name__)

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
OUTBOX_DAYS = 14   # keep retrying an email this long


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
        before = copy.deepcopy(sstate)
        url_for_status = src.url or scfg.get("status_url", "")
        try:
            candidates = src.fetch(sstate)
        except Exception as exc:
            msg = _short_error(exc)
            log.warning("%s failed: %s", src.name, msg)
            state.restore_source(src.key, before)  # or the next run would skip what this one found
            state.record_failure(src.key, src.name, url_for_status, today, msg)
            report["sources"][src.key] = {"ok": False, "error": msg}
            continue

        added = 0
        for item in candidates:
            if state.is_seen(item.id):
                continue
            state.mark_seen(item.id, today)
            if src.filter and item.kind != NEEDS_CHECK and not profile.matches(f"{item.title}\n{item.text}"):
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
    if state.last_digest is None:
        return WEEKDAYS[today.weekday()] == day
    # due if the most recent digest day has passed without one, so a failed Monday is made up on Tuesday
    latest = today - timedelta(days=(today.weekday() - WEEKDAYS.index(day)) % 7)
    return state.last_digest < latest.isoformat()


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
        subject, md, html = render(mine, sub, cfg, state.health(), today, period_start,
                                   hidden=[i for i in items if not sub.wants(i)])
        md_path, html_path = deliver.write_files(out_dir, sub.slug, md, html)
        written += [md_path, html_path]
        if can_email and sub.email:
            state.data["outbox"].append({"slug": sub.slug, "subject": subject, "written": today.isoformat(),
                                         "md": md_path.as_posix(), "html": html_path.as_posix()})
    state.clear_pending()
    state.set_last_digest(today)
    return written


def send_outbox(state: State, subscribers_cfg: dict | None, today: date) -> int:
    """Email every unsent digest. Failures stay queued for the next run; returns how many are left.

    The queue holds subscriber slugs, never addresses, because state.json is committed to the repo.
    """
    if not state.data["outbox"] or not deliver.smtp_configured():
        return 0
    emails = {s.slug: s.email for s in load_subscribers(subscribers_cfg)}
    left = []
    for job in state.data["outbox"]:
        to = emails.get(job["slug"])
        if not to:
            continue  # unsubscribed since
        try:
            deliver.send_email(to, job["subject"], Path(job["md"]).read_text(encoding="utf-8"),
                               Path(job["html"]).read_text(encoding="utf-8"))
        except Exception as exc:  # the message can contain the address, so log only the type
            log.error("Email for subscriber '%s' failed (%s)", job["slug"], type(exc).__name__)
            if (today - date.fromisoformat(job["written"])).days < OUTBOX_DAYS:
                left.append(job)
            else:
                log.error("Gave up on the %s digest for '%s'", job["written"], job["slug"])
    state.data["outbox"] = left
    return len(left)


def test_email(cfg: dict, today: date, out_dir: str | Path) -> tuple[Path, bool]:
    """Build a digest of everything in the lookback window and email it to the sending address only.

    Works on a throwaway state, so it never touches the real digest, its queue or the subscribers.
    Returns the HTML file and whether an email was sent.
    """
    state = State(Path(out_dir) / "unused.json")
    collect(cfg, state, today)
    sub = load_subscribers(None)[0]
    subject, md, html = render(state.pending_items(), sub, cfg, state.health(), today,
                               (today - timedelta(days=int(cfg["digest"].get("first_run_lookback_days", 45)))).isoformat())
    _, html_path = deliver.write_files(Path(out_dir), "test", md, html)
    if not deliver.smtp_configured():
        return html_path, False
    deliver.send_email(os.environ["SMTP_USER"], f"[Test] {subject}", md, html)
    return html_path, True


def import_page(cfg: dict, state: State, key: str, html: str, today: date) -> int:
    """Feed a page saved from a browser to its page watcher. Returns the number of new items."""
    scfg = next((s for s in cfg.get("sources", []) if s["key"] == key and s["type"] == "page_watch"), None)
    if scfg is None:
        raise ValueError(f"No page_watch source called {key!r} in the config")
    ctx = Context(today=today, first_run=False, lookback_start=today, profile=Profile.from_config(cfg.get("profile", {})))
    items = [i for i in build_source(scfg, ctx).compare(html, state.source(key)) if not state.is_seen(i.id)]
    for item in items:
        state.mark_seen(item.id, today)
        item.collected = today.isoformat()
        tag(item)
    summarise_items(items, cfg.get("summariser", {}), cfg.get("profile", {}).get("topic", "new regulation"))
    for item in items:
        state.add_pending(item)
    state.record_manual(key, today)
    return len(items)


def _short_error(exc: Exception) -> str:
    resp = getattr(exc, "response", None)
    if resp is not None and getattr(resp, "status_code", None):
        return f"HTTP {resp.status_code}"
    return f"{type(exc).__name__}: {exc}"[:200]
