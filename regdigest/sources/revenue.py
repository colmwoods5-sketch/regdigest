"""Revenue eCustoms Helpdesk notifications (PDFs listed on one index page).

Titles are just numbers, so each new PDF is downloaded once and its text is
matched against the niche keywords.
"""
from __future__ import annotations

import io
import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from pypdf import PdfReader

from .. import http
from ..models import NEEDS_CHECK, Item
from .base import Source, clean_ws

DEFAULT_URL = ("https://www.revenue.ie/en/customs/businesses/electronic-systems/ais/"
               "ecustoms-notifications/index.aspx")

MAX_TRIES = 5   # daily runs before giving up on an unreadable PDF


class RevenueECustoms(Source):
    default_group = "ie_authorities"

    def fetch(self, st: dict) -> list[Item]:
        index_url = self.url or DEFAULT_URL
        resp = http.get(index_url)
        soup = BeautifulSoup(resp.text, "html.parser")
        checked = set(st.get("checked", []))
        retries = st.setdefault("unreadable", {})
        max_new = int(self.cfg.get("max_pdfs_per_run", 40))
        items = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if not re.search(r"notification.*\.pdf$", href, re.I):
                continue
            url = urljoin(index_url, href)
            if url in checked or len(items) >= max_new:
                continue
            try:
                text = pdf_text(http.get(url).content)
            except Exception:  # one bad PDF should not stop the source
                retries[url] = retries.get(url, 0) + 1
                if retries[url] >= MAX_TRIES:   # stop trying, but say so in the digest
                    checked.add(url)
                    retries.pop(url)
                    items.append(self.make_item(
                        id=f"revenue:{url}", title=f"{clean_ws(a.get_text()) or 'eCustoms notification'}: "
                        "could not be read automatically", url=url, date=self.ctx.today.isoformat(),
                        kind=NEEDS_CHECK, text="The bot could not read this PDF, so it may or may not be "
                                               "relevant. Please open it."))
                continue
            checked.add(url)
            retries.pop(url, None)
            items.append(self.make_item(
                id=f"revenue:{url}", title=notification_title(a.get_text(), text),
                url=url, date=issue_date(text), kind="Revenue notification",
                text=body_text(text)[:8000]))
        st["checked"] = sorted(checked)[-500:]
        return items


def pdf_text(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    text = "\n".join((p.extract_text() or "") for p in reader.pages[:6])
    return re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)  # re-join hyphenated line breaks


def body_text(text: str) -> str:
    """Drop the notification's header block; keep 'Who should read' up front."""
    who = re.search(r"Who should read:\s*(.+?)\n\s*(?:Related Notification|Issued by)", text, re.S)
    end = re.search(r"Issue Date:[^\n]*\n", text)
    body = text[end.end():] if end else text
    body = "\n".join(ln for ln in body.split("\n")
                     if ln.strip() and not re.match(r"\s*Page \d+ of \d+", ln))
    if who:
        body = f"Who should read: {clean_ws(who.group(1)).rstrip('.')}.\n{body}"
    return body.strip()


def notification_title(link_text: str, text: str) -> str:
    label = clean_ws(link_text) or "eCustoms notification"
    m = re.search(r"Subject:\s*(.+)", text)
    subject = clean_ws(m.group(1)) if m else ""
    return f"{label}: {subject}" if subject else label


def issue_date(text: str) -> str | None:
    m = re.search(r"Issue Date:\s*(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\s+(\d{4})", text)
    if not m:
        return None
    try:
        return datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%d %B %Y").date().isoformat()
    except ValueError:
        return None
