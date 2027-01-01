"""Write digests to disk and (optionally) email them via SMTP.

Email settings come from environment variables only (never from files):
  SMTP_USER, SMTP_PASSWORD, SMTP_HOST (not needed for a Gmail address), SMTP_PORT (default 587), SMTP_FROM
"""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from pathlib import Path


def write_files(out_dir: Path, slug: str, markdown: str, html: str) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / f"digest-{slug}.md"
    html_path = out_dir / f"digest-{slug}.html"
    md_path.write_text(markdown, encoding="utf-8")
    html_path.write_text(html, encoding="utf-8")
    return md_path, html_path


def smtp_host() -> str:
    host = os.environ.get("SMTP_HOST") or ""
    if not host and (os.environ.get("SMTP_USER") or "").lower().endswith(("@gmail.com", "@googlemail.com")):
        host = "smtp.gmail.com"
    return host


def smtp_configured() -> bool:
    return bool(smtp_host() and os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASSWORD"))


def send_email(to: str, subject: str, markdown: str, html: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.environ.get("SMTP_FROM") or os.environ["SMTP_USER"]
    msg["To"] = to
    msg.set_content(markdown)
    msg.add_alternative(html, subtype="html")
    port = int(os.environ.get("SMTP_PORT") or 587)  # GitHub passes an unset secret as ""
    ssl = port == 465
    with (smtplib.SMTP_SSL if ssl else smtplib.SMTP)(smtp_host(), port, timeout=60) as s:
        if not ssl:
            s.starttls()
        s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        s.send_message(msg)
