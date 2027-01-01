"""Regression tests: nothing relevant may be lost, hidden or drowned in noise."""
import json
from datetime import date

import pytest

from regdigest import __main__ as cli
from regdigest import annex, deliver
from regdigest.core import collect, digest_due, make_digest, send_outbox
from regdigest.models import NEEDS_CHECK, Item
from regdigest.relevance import Subscriber, load_subscribers, tag
from regdigest.state import State
from regdigest.summarise import fallback_summary


def si_table(*rows):
    return "<table>" + "".join(
        f'<tr><td>{n}</td><td><a href="/eli/2026/si/{n}/made/en/print">{t}</a></td></tr>' for n, t in rows) + "</table>"


def only(cfg, key):
    return {**cfg, "sources": [s for s in cfg["sources"] if s["key"] == key]}


def titles(st):
    return [i.title for i in st.pending_items()]


# ---------------- Statute Book ----------------
def test_new_year_list_missing_does_not_lose_old_year_sis(cfg, web):
    cfg, st = only(cfg, "eisb"), State(cfg["digest"]["state_file"])
    web.set("/eli/2026/", si_table((1, "Old Order 2026")))
    collect(cfg, st, date(2026, 12, 15))
    web.set("/eli/2026/", si_table((1, "Old Order 2026"), (2, "Deforestation-Free Products Regulations 2026")))
    web.set("/eli/2027/", "not found", status=404)
    report = collect(cfg, st, date(2027, 1, 1))
    assert report["sources"]["eisb"]["ok"]
    assert titles(st) == ["S.I. No. 2 of 2026: Deforestation-Free Products Regulations 2026"]
    assert "2027 list is not published yet" in st.health()["eisb"]["notes"][0]


def test_404_outside_january_is_still_a_failure(cfg, web):
    st = State(cfg["digest"]["state_file"])
    web.set("/eli/", "gone", status=404)
    assert not collect(only(cfg, "eisb"), st, date(2027, 2, 15))["sources"]["eisb"]["ok"]


def test_si_published_out_of_order_is_found(cfg, web):
    cfg, st = only(cfg, "eisb"), State(cfg["digest"]["state_file"])
    web.set("/eli/2026/", si_table((1, "A"), (3, "C")))
    collect(cfg, st, date(2026, 12, 15))
    web.set("/eli/2026/", si_table((1, "A"), (2, "EUDR Order"), (3, "C")))
    collect(cfg, st, date(2026, 12, 16))
    assert titles(st) == ["S.I. No. 2 of 2026: EUDR Order"]


# ---------------- any source ----------------
def test_failed_source_keeps_its_previous_state(cfg, web, monkeypatch):
    cfg, st = only(cfg, "page"), State(cfg["digest"]["state_file"])
    st.source("page")["lines"] = ["before"]

    def half_done(self, sstate):
        sstate["lines"] = ["after"]
        raise RuntimeError("network dropped")

    monkeypatch.setattr("regdigest.sources.page_watch.PageWatch.fetch", half_done)
    collect(cfg, st, date(2026, 12, 15))
    assert st.source("page")["lines"] == ["before"]


def test_unreadable_revenue_pdf_is_retried_then_flagged(cfg, web):
    cfg, st = only(cfg, "rev"), State(cfg["digest"]["state_file"])
    web.file("customs/index.aspx", "revenue_index.html")
    web.set(".pdf", "busy", status=503)
    for d in range(1, 5):
        collect(cfg, st, date(2026, 12, d))
    assert not st.pending_items()
    web.routes.pop(".pdf")
    web.set(".pdf", "busy", status=503)
    collect(cfg, st, date(2026, 12, 5))
    assert st.pending_items() and all(i.kind == NEEDS_CHECK for i in st.pending_items())


# ---------------- routing ----------------
NOTICE = ("Who should read: All importers, exporters and all involved in lodging electronic customs declarations. "
          "From 30 December 2026 the DDS reference must be entered at item level. " + "Further detail follows. " * 20
          + "Several C codes may be used, e.g. for a wooden chair with leather seat.")


def test_notice_for_all_importers_is_not_hidden_by_an_example():
    it = tag(Item(id="n", source="rev", source_name="Revenue", group="ie_authorities",
                  title="eCustoms Notification 34 2026: AIS update", url="", text=NOTICE))
    assert it.commodities == []
    assert Subscriber("Coffee", "c", cn_codes=["0901"]).wants(it)


def test_passing_mention_in_a_long_text_is_not_the_subject():
    text = "Operators submit statements in the Information System. " * 20 + "For example, a wooden chair."
    assert tag(Item(id="n", source="s", source_name="S", group="eu_law", title="System guide", url="", text=text)).commodities == []


def test_filtered_items_are_still_listed_by_title(cfg):
    st = State(cfg["digest"]["state_file"])
    st.add_pending(tag(Item(id="w", source="s", source_name="S", group="eu_law", title="Timber rules", url="https://x.test")))
    paths = make_digest(cfg, st, {"subscribers": [{"name": "C", "slug": "c", "cn_codes": ["0901"]}]}, date(2026, 12, 14))
    for p in paths:
        text = p.read_text(encoding="utf-8")
        assert "Also published, for other commodities" in text and "Timber rules" in text


# ---------------- Annex I ----------------
@pytest.mark.parametrize("code,commodity", [
    ("2101 11", "coffee"), ("2101", "coffee"), ("0206 21", "cattle"), ("9401 61", "wood"), ("9403 50", "wood"),
    ("4012 90 30", "rubber"), ("1201 90", "soya"), ("3401 11", "oil palm"),
    ("4107", None), ("4010", None), ("4016", None), ("4012 11", None), ("1201 10", None), ("9401 20", None), ("4901", None)])
def test_annex_as_amended(code, commodity):
    assert annex.commodity_for_code(code) == commodity


def test_subscriber_is_told_about_changed_codes():
    notes = Subscriber("S", "s", cn_codes=["4107", "2101 11", "0901"]).code_notes(date(2027, 1, 4))
    assert len(notes) == 2 and "taken out" in notes[0] and "only covered from 30 Dec 2027" in notes[1]
    assert Subscriber("S", "s", cn_codes=["2101 11"]).code_notes(date(2028, 1, 3)) == []


def test_unknown_code_means_nothing_is_filtered():
    s = Subscriber("S", "s", cn_codes=["8703"])
    assert s.wants(Item(id="w", source="", source_name="", group="", title="", url="", commodities=["wood"]))
    assert "8703" in s.code_notes(date(2027, 1, 4))[0]


# ---------------- page noise ----------------
BOX = ("<p>Related Stories</p><p>11 December 2026</p><p>Commission opens new EUDR repositories</p>"
       "<p>10 December 2026</p><p>Finnish study looks at flying squirrels and lizards</p><p>See all</p>")


def page(*parts):
    return "<html><body><main><p>Guidance on the EUDR for operators and traders.</p>" + "".join(parts) + "</main></body></html>"


@pytest.fixture
def watched(cfg, web):
    c = only(cfg, "page")
    c["sources"][0]["news_sections"] = [{"from": "Related Stories", "to": "See all"}]
    st = State(c["digest"]["state_file"])

    def visit(day, *parts):
        web.set("example.test/eudr", page(*parts))
        collect(c, st, date(2026, 12, day))
        return titles(st)
    return visit


def test_disappearing_news_box_is_not_a_change(watched):
    watched(14, BOX)
    assert watched(15) == []
    assert watched(16, BOX) == []


def test_new_eudr_headline_is_reported_once(watched):
    watched(14, BOX)
    new = BOX.replace("<p>Related Stories</p>", "<p>Related Stories</p><p>15 December 2026</p><p>EU deforestation law to apply</p>"
                                                "<p>15 December 2026</p><p>New water strategy</p>")
    assert watched(15, new) == ["EU deforestation law to apply"]
    watched(16)
    assert watched(17, new) == ["EU deforestation law to apply"]


def test_buttons_are_ignored_but_short_dates_and_versions_are_not(watched):
    watched(14, "<p>FAQ version 5</p>")
    assert watched(15, "<p>FAQ version 5</p><p>Previous</p><p>Play</p>") == []
    assert len(watched(16, "<p>FAQ version 6</p>")) == 1


def test_revert_to_an_earlier_version_is_reported(watched):
    rule = "<p>Micro operators are exempt from this obligation.</p>"
    watched(14, rule)
    assert len(watched(15)) == 1
    assert len(watched(16, rule)) == 2
    assert len(watched(17)) == 3


# ---------------- saved pages ----------------
def test_import_page_cli(cfg, web, tmp_path, capsys):
    import yaml
    cfg_file, saved = tmp_path / "c.yaml", tmp_path / "p.html"
    cfg_file.write_text(yaml.safe_dump(cfg))
    args = ["import-page", "page", str(saved), "--config", str(cfg_file), "--today"]
    saved.write_text(page())
    assert cli.main(args + ["2026-12-14"]) == 0
    saved.write_text(page("<p>Importers of coffee must now include the DDS reference.</p>"))
    assert cli.main(args + ["2026-12-15"]) == 0
    st = State(cfg["digest"]["state_file"])
    assert len(st.pending_items()) == 1 and st.health()["page"]["last_manual"] == "2026-12-15"
    assert cli.main(["import-page", "eurlex", str(saved), "--config", str(cfg_file)]) == 2


# ---------------- digest day and email ----------------
def test_missed_monday_is_made_up(cfg):
    st = State(cfg["digest"]["state_file"])
    st.set_last_digest(date(2026, 12, 28))
    assert not digest_due(cfg, st, date(2027, 1, 3))
    assert digest_due(cfg, st, date(2027, 1, 4)) and digest_due(cfg, st, date(2027, 1, 5))
    st.set_last_digest(date(2027, 1, 5))
    assert not digest_due(cfg, st, date(2027, 1, 6)) and digest_due(cfg, st, date(2027, 1, 11))


def test_failed_email_is_queued_without_the_address_and_retried(cfg, monkeypatch, caplog):
    for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.setenv(k, "x")
    monkeypatch.setenv("SUBSCRIBER_EMAILS", '{"a": "secret@person.ie"}')
    subs = {"subscribers": [{"name": "A", "slug": "a"}]}
    st = State(cfg["digest"]["state_file"])

    def down(to, *a):
        raise OSError(f"{to} refused")

    monkeypatch.setattr(deliver, "send_email", down)
    make_digest(cfg, st, subs, date(2026, 12, 14))
    assert send_outbox(st, subs, date(2026, 12, 14)) == 1
    assert "secret@person.ie" not in json.dumps(st.data) + caplog.text
    sent = []
    monkeypatch.setattr(deliver, "send_email", lambda to, subject, md, html: sent.append((to, subject)))
    assert send_outbox(st, subs, date(2026, 12, 15)) == 0
    assert sent == [("secret@person.ie", "Test Digest: 0 updates (14 Dec 2026)")] and st.data["outbox"] == []


def test_blank_smtp_port_uses_the_default(monkeypatch):
    ports = []

    class Fake:
        def __init__(self, host, port, timeout): ports.append(port)
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self): pass
        def login(self, *a): pass
        def send_message(self, m): pass

    monkeypatch.setattr(deliver.smtplib, "SMTP", Fake)
    for k, v in {"SMTP_HOST": "h", "SMTP_USER": "u@x.ie", "SMTP_PASSWORD": "p", "SMTP_PORT": "", "SMTP_FROM": ""}.items():
        monkeypatch.setenv(k, v)
    deliver.send_email("a@b.ie", "s", "m", "<p>m</p>")
    assert ports == [587]


def test_bad_email_secret_does_not_leak(monkeypatch):
    monkeypatch.setenv("SUBSCRIBER_EMAILS", "secret@person.ie")
    with pytest.raises(ValueError) as e:
        load_subscribers({"subscribers": [{"slug": "a"}]})
    assert "secret@person.ie" not in str(e.value)


# ---------------- extracts ----------------
def test_extract_contains_the_rule():
    from pathlib import Path
    from regdigest.sources.revenue import body_text, pdf_text
    pdf = (Path(__file__).parent / "fixtures" / "revenue_n30.pdf").read_bytes()
    out = fallback_summary(Item(id="r", source="r", source_name="R", group="g", title="t", url="",
                                kind="Revenue notification", text=body_text(pdf_text(pdf))))
    assert "will be rejected" in out and "mandatory" in out and len(out) <= 820


# ---------------- test email ----------------
def test_test_email_goes_only_to_the_sender_and_changes_nothing(cfg, standard_routes, tmp_path, monkeypatch):
    from regdigest.core import test_email as send_test
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.setenv("SMTP_USER", "me@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "p")
    monkeypatch.setenv("SUBSCRIBER_EMAILS", '{"all": "customer@x.ie"}')
    sent = []
    monkeypatch.setattr(deliver, "send_email", lambda to, subject, md, html: sent.append((to, subject, html)))
    path, ok = send_test(cfg, date(2026, 12, 14), tmp_path / "t")
    assert ok and [s[0] for s in sent] == ["me@gmail.com"] and sent[0][1].startswith("[Test] ")
    assert "eCustoms Notification" in sent[0][2] and path.exists()
    assert not State(cfg["digest"]["state_file"]).initialised and not (tmp_path / "out").exists()
    monkeypatch.delenv("SMTP_PASSWORD")
    assert send_test(cfg, date(2026, 12, 14), tmp_path / "t")[1] is False and len(sent) == 1
