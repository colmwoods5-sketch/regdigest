"""Command line.

  python -m regdigest run            collect, then send the digest if it is due
  python -m regdigest run --force-digest
  python -m regdigest collect        only check sources
  python -m regdigest digest         only build/send the digest from what is pending
  python -m regdigest check          test every source once, change nothing
  python -m regdigest test-email     email yourself a digest of the last 45 days, change nothing
  python -m regdigest import-page KEY FILE.html
                                     compare a page you saved from your browser (for sites that block bots)
"""
from __future__ import annotations

import argparse
import copy
import logging
import sys
import tempfile
from datetime import date
from pathlib import Path

import yaml

from .core import collect, digest_due, import_page, make_digest, send_outbox, test_email
from .state import State


def load_yaml(path: str | None) -> dict | None:
    if not path:
        return None
    p = Path(path)
    if not p.exists():
        return None
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="regdigest", description="Irish regulatory-change digest bot")
    ap.add_argument("command", choices=["run", "collect", "digest", "check", "import-page", "test-email"])
    ap.add_argument("page", nargs="*", metavar="KEY FILE", help="for import-page: the source key and the saved page")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--subscribers", default="subscribers.yaml")
    ap.add_argument("--force-digest", action="store_true", help="send the digest now, whatever the day")
    ap.add_argument("--no-email", action="store_true", help="write files only")
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD), for testing")
    ap.add_argument("--only", nargs="*", help="only these source keys")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    cfg = load_yaml(args.config)
    if cfg is None:
        print(f"Config file not found: {args.config}", file=sys.stderr)
        return 2
    subs_cfg = load_yaml(args.subscribers)
    today = date.fromisoformat(args.today) if args.today else date.today()

    if args.command == "check":
        # run against a throwaway copy of the state so nothing is changed
        real = State(cfg["digest"].get("state_file", "state/state.json"))
        with tempfile.TemporaryDirectory() as td:
            tmp = State(Path(td) / "state.json")
            tmp.data = copy.deepcopy(real.data)
            report = collect(cfg, tmp, today, only=args.only)
        for key, r in report["sources"].items():
            status = "OK " if r["ok"] else "FAIL"
            detail = f"{r.get('candidates', 0)} checked, {r.get('new', 0)} new & relevant" if r["ok"] else r["error"]
            print(f"[{status}] {key}: {detail}")
        return 0 if all(r["ok"] for r in report["sources"].values()) else 1

    if args.command == "test-email":
        try:
            path, sent = test_email(cfg, today, "test-output")
        except Exception as exc:  # mail errors can contain the address, so print only the type
            print(f"The test email could not be sent ({type(exc).__name__}). Check SMTP_USER and SMTP_PASSWORD.", file=sys.stderr)
            return 1
        print(f"Digest written: {path}")
        print("Test email sent to the SMTP_USER address." if sent
              else "No email sent: SMTP_USER and SMTP_PASSWORD are not set.")
        return 0

    state = State(cfg["digest"].get("state_file", "state/state.json"))
    if args.command == "import-page":
        if len(args.page) != 2:
            ap.error("import-page needs a source key and a file, e.g. import-page dafm_eudr page.html")
        key, file = args.page
        try:
            n = import_page(cfg, state, key, Path(file).read_text(encoding="utf-8", errors="replace"), today)
        except (ValueError, OSError) as exc:
            print(exc, file=sys.stderr)
            return 2
        state.save()
        print(f"{key}: {n} change(s) added to the next digest. (The first import only records a baseline.)")
        return 0
    if args.page:
        ap.error(f"unexpected: {' '.join(args.page)}")
    if args.command in ("run", "collect"):
        report = collect(cfg, state, today, only=args.only)
        state.save()
        bad = [k for k, r in report["sources"].items() if not r["ok"]]
        print(f"Collected: {report['new_items']} new relevant item(s); "
              f"{len(state.pending_items())} pending for the next digest."
              + (f" Sources with problems: {', '.join(bad)}" if bad else ""))

    if args.command == "digest" or (args.command == "run" and (args.force_digest or digest_due(cfg, state, today))):
        paths = make_digest(cfg, state, subs_cfg, today, send=not args.no_email)
        state.save()
        print("Digest written:\n  " + "\n  ".join(str(p) for p in paths))
    if args.command in ("run", "digest") and not args.no_email:
        unsent = send_outbox(state, subs_cfg, today)
        state.save()
        if unsent:
            print(f"{unsent} email(s) could not be sent; they will be retried on the next run.", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
