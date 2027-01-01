"""Irish Statute Book: chronological list of statutory instruments for the year.

Every SI on the list is a candidate (titles are matched against the niche
keywords) and the collector drops the ones already seen. Comparing with "the highest
number so far" would miss SIs that are published out of order. Very recent SIs are
often PDF-only on the eISB.
"""
from __future__ import annotations

import re
from datetime import timedelta

import requests
from bs4 import BeautifulSoup

from .. import http
from ..models import Item
from .base import Source, clean_ws

BASE = "https://www.irishstatutebook.ie"


class EisbStatutoryInstruments(Source):
    default_group = "ie_legislation"

    def fetch(self, st: dict) -> list[Item]:
        years = sorted({self.ctx.today.year, (self.ctx.today - timedelta(days=21)).year})
        items: list[Item] = []
        for y in years:
            try:
                resp = http.get(f"{BASE}/eli/{y}/statutory.html")
            except requests.HTTPError as exc:
                # early in January the new year's list does not exist yet
                missing = getattr(exc.response, "status_code", None) == 404
                if missing and y == self.ctx.today.year and self.ctx.today.month == 1 and len(years) > 1:
                    self.notes.append(f"The {y} list is not published yet; the {y - 1} list was checked.")
                    continue
                raise
            rows = parse_si_table(resp.text, y)
            for no, title, url in rows:
                items.append(self.make_item(
                    id=f"eisb:{y}:{no}", title=f"S.I. No. {no} of {y}: {title}",
                    url=url, date=None, kind="Statutory instrument", text=title))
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
