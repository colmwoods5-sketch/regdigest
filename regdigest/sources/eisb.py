"""Irish Statute Book: chronological list of statutory instruments for the year.

New SI numbers since the last run become candidate items (titles are matched
against the niche keywords). Very recent SIs are often PDF-only on the eISB.
"""
from __future__ import annotations

import re
from datetime import timedelta

from bs4 import BeautifulSoup

from .. import http
from ..models import Item
from .base import Source, clean_ws

BASE = "https://www.irishstatutebook.ie"


class EisbStatutoryInstruments(Source):
    default_group = "ie_legislation"

    def fetch(self, st: dict) -> list[Item]:
        years = sorted({self.ctx.today.year, (self.ctx.today - timedelta(days=21)).year})
        last = st.setdefault("last_si", {})
        items: list[Item] = []
        for y in years:
            resp = http.get(f"{BASE}/eli/{y}/statutory.html")
            rows = parse_si_table(resp.text, y)
            prev = int(last.get(str(y), 0))
            for no, title, url in rows:
                if no > prev:
                    items.append(self.make_item(
                        id=f"eisb:{y}:{no}", title=f"S.I. No. {no} of {y}: {title}",
                        url=url, date=None, kind="Statutory instrument", text=title))
            if rows:
                last[str(y)] = max(prev, max(r[0] for r in rows))
        return items


def parse_si_table(html: str, year: int) -> list[tuple[int, str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        num = clean_ws(tds[0].get_text())
        if not num.isdigit():
            continue
        title = clean_ws(tds[1].get_text()).rstrip(".")
        link = tds[1].find("a", href=True)
        pdf = tr.find("a", href=re.compile(r"\.pdf$"))
        if link:
            url = BASE + link["href"] if link["href"].startswith("/") else link["href"]
        elif pdf:
            url = f"{BASE}/pdf/{year}/en.si.{year}.{int(num):04d}.pdf"
        else:
            url = f"{BASE}/eli/{year}/statutory.html"
        out.append((int(num), title, url))
    return out
