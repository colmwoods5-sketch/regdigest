"""GOV.UK Content API. Each published change to a watched page carries a
change note, which becomes an item (ideal for the Northern Ireland EUDR guidance)."""
from __future__ import annotations

from .. import http
from ..models import Item
from .base import Source, clean_ws


class GovUkPages(Source):
    default_group = "ni_uk"
    default_filter = False   # watched pages are chosen to be on-topic

    def fetch(self, st: dict) -> list[Item]:
        items = []
        last = st.setdefault("last_change", {})
        for path in self.cfg.get("paths", []):
            path = "/" + path.strip("/")
            data = http.get(f"https://www.gov.uk/api/content{path}").json()
            title = data.get("title", path)
            url = "https://www.gov.uk" + data.get("base_path", path)
            changes = (data.get("details") or {}).get("change_history") or []
            seen_upto = last.get(path, "")
            for ch in changes:
                ts = ch.get("public_timestamp", "")
                if ts and ts > seen_upto:
                    items.append(self.make_item(
                        id=f"govuk:{path}|{ts}", title=f"{title}: updated",
                        url=url, date=ts[:10], kind="Guidance update",
                        text=clean_ws(ch.get("note", "")),
                    ))
            if changes:
                last[path] = max([seen_upto] + [c.get("public_timestamp", "") for c in changes])
        return items
