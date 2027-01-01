"""End-to-end tests of collect -> digest with all network calls faked."""
from datetime import date

from regdigest import summarise
from regdigest.core import collect, digest_due, make_digest
from regdigest.state import State

TODAY = date(2026, 12, 14)  # a Monday


def run_collect(cfg, today=TODAY):
    st = State(cfg["digest"]["state_file"])
    report = collect(cfg, st, today)
    st.save()
    return st, report


def test_first_run_collects_relevant_items(cfg, standard_routes):
    st, report = run_collect(cfg)
    assert all(r["ok"] for r in report["sources"].values()), report
    items = {i.id: i for i in st.pending_items()}
    # EUR-Lex: only the EUDR act, not the unrelated ones
    eur = [i for i in items.values() if i.source == "eurlex"]
    assert [i.title[:48] for i in eur] == ["Commission Delegated Regulation (EU) 2026/2102 o"]
    assert "9403 50" in eur[0].cn_codes and eur[0].commodities == []  # it changes the whole product list, so it goes to everyone
    # Revenue notification found via the PDF text, with a clean summary
    rev = [i for i in items.values() if i.source == "rev"][0]
    assert rev.date == "2026-11-30"
    assert rev.summary.startswith("Who should read: All importers")
    assert "Issued by" not in rev.summary
    # GOV.UK change notes within the lookback window
    assert any(i.source == "gov" for i in items.values())
    # eISB: nothing relevant in the fixture
    assert not any(i.source == "eisb" for i in items.values())
    # Oireachtas: Bill still awaited
    assert "Still awaited" in st.health()["oir"]["notes"][0]
    # page watch: baseline only
    assert not any(i.source == "page" for i in items.values())


def test_second_run_has_no_duplicates_and_detects_changes(cfg, standard_routes):
    st, _ = run_collect(cfg)
    first = len(st.pending_items())
    web = standard_routes
    web.file("api.oireachtas.ie", "oireachtas_with.json")
    web.file("irishstatutebook.ie/eli/", "eisb_new.html")
    web.set("example.test/eudr", "<html><body><main><p>Guidance on EUDR.</p>"
                                 "<p>Operators of coffee must now include the DDS reference.</p>"
                                 "<p>Last updated: 9 December 2026</p></main></body></html>")
    st2, report = run_collect(cfg, date(2026, 12, 21))
    new = st2.pending_items()[first:]
    kinds = sorted(i.source for i in new)
    assert kinds == ["eisb", "oir", "page"], [i.title for i in new]
    page = [i for i in new if i.source == "page"][0]
    assert "+ Operators of coffee" in page.text and page.commodities == ["coffee"]
    assert "Deforestation and Forest Degradation Bill 2026: First Stage" in [i for i in new if i.source == "oir"][0].title
    assert st2.health()["oir"]["notes"] == []  # no longer awaited


def test_last_updated_only_change_is_ignored(cfg, standard_routes):
    run_collect(cfg)
    standard_routes.set("example.test/eudr", "<html><body><main><p>Guidance on EUDR.</p>"
                                             "<p>Last updated: 14 December 2026</p></main></body></html>")
    st, _ = run_collect(cfg, date(2026, 12, 15))
    assert not any(i.source == "page" for i in st.pending_items())


def test_source_failure_is_reported_not_fatal(cfg, standard_routes):
    standard_routes.set("example.test/eudr", "blocked", status=403)
    st, report = run_collect(cfg)
    assert report["sources"]["page"] == {"ok": False, "error": "HTTP 403"}
    assert report["sources"]["eurlex"]["ok"]
    assert st.health()["page"]["consecutive_failures"] == 1


def test_digest_personalisation_and_reset(cfg, standard_routes, tmp_path):
    st, _ = run_collect(cfg)
    n = len(st.pending_items())
    subs = {"subscribers": [
        {"name": "All", "slug": "all"},
        {"name": "Furniture", "slug": "furniture", "cn_codes": ["9403 50"]},
    ]}
    paths = make_digest(cfg, st, subs, TODAY, send=False)
    names = sorted(p.name for p in paths)
    assert names == ["digest-all.html", "digest-all.md", "digest-furniture.html", "digest-furniture.md"]
    furn = next(p for p in paths if p.name == "digest-furniture.md").read_text(encoding="utf-8")
    assert "mentions your code 9403 50" in furn
    assert "in 16 days" in furn and "not legal advice" in furn
    allmd = next(p for p in paths if p.name == "digest-all.md").read_text(encoding="utf-8")
    assert allmd.count("### [") == n
    assert st.pending_items() == [] and st.last_digest == "2026-12-14"
    assert not digest_due(cfg, st, TODAY)


def test_empty_digest(cfg, standard_routes, tmp_path):
    st = State(cfg["digest"]["state_file"])
    paths = make_digest(cfg, st, None, TODAY, send=False)
    md = paths[0].read_text(encoding="utf-8")
    assert "No relevant changes" in md
    html = paths[1].read_text(encoding="utf-8")
    assert "Test Digest: 0 updates" in html


def test_ai_summary_request(monkeypatch, cfg):
    from regdigest.models import Item
    calls = {}

    class R:
        def raise_for_status(self): pass
        def json(self): return {"content": [{"type": "text", "text": "The Commission updated Annex I."}]}

    def fake_post(url, headers, json, timeout):
        calls.update(url=url, headers=headers, body=json)
        return R()

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(summarise.requests, "post", fake_post)
    it = Item(id="a", source="s", source_name="EUR-Lex", group="eu_law", title="Act", url="u", text="Annex I text")
    summarise.summarise_items([it], {"model": "claude-haiku-5-5"}, "the EUDR")
    assert it.summary == "The Commission updated Annex I." and it.summary_by_ai
    assert calls["body"]["model"] == "claude-haiku-5-5"
    assert calls["headers"]["x-api-key"] == "test-key"
    assert "Annex I text" in calls["body"]["messages"][0]["content"]
