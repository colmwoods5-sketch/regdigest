"""Houses of the Oireachtas open-data API: Bills and their stages.

Every time a matching Bill moves to a new stage (or changes status), that is a
new item. `expect` lists Bills you are waiting for; until one appears, the
digest says it has not been initiated yet.
"""
from __future__ import annotations

import re

from .. import http
from ..models import Item
from .base import Source, clean_ws

API = "https://api.oireachtas.ie/v1/legislation"


class OireachtasBills(Source):
    default_group = "ie_legislation"

    def fetch(self, st: dict) -> list[Item]:
        years = sorted({self.ctx.today.year, self.ctx.today.year - 1})
        bills = []
        for y in years:
            resp = http.get(API, params={"bill_year": y, "limit": 1000, "lang": "en"})
            bills += [r["bill"] for r in resp.json().get("results", [])]

        items = []
        for b in bills:
            short = clean_ws(b.get("shortTitleEn", ""))
            long_title = clean_ws(re.sub(r"<[^>]+>", " ", b.get("longTitleEn") or ""))
            stage = (b.get("mostRecentStage") or {}).get("event") or {}
            stage_name = stage.get("showAs", "")
            house = (stage.get("house") or stage.get("chamber") or {}).get("showAs", "")
            dates = stage.get("dates") or [{}]
            stage_date = dates[0].get("date")
            status = b.get("status", "")
            url = f"https://www.oireachtas.ie/en/bills/bill/{b.get('billYear')}/{b.get('billNo')}/"
            title = f"{short}: {stage_name}" + (f" ({house})" if house else "")
            if status and status not in ("Current",):
                title += f" [{status}]"
            items.append(self.make_item(
                id=f"oireachtas:{b.get('uri')}|{stage_name}|{house}|{status}",
                title=title, url=url, date=stage_date or (b.get("lastUpdated") or "")[:10] or None,
                kind="Bill stage", text=f"{short}. {long_title}",
            ))

        for expected in self.cfg.get("expect", []) or []:
            found = [b for b in bills if expected.lower() in (b.get("shortTitleEn") or "").lower()]
            if not found:
                self.notes.append(
                    f"Still awaited: no Bill matching “{expected}” has been initiated "
                    f"in the Oireachtas ({self.ctx.today:%d %b %Y}).")
        return items
