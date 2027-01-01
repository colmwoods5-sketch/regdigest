"""Render a digest as Markdown and as email-friendly HTML."""
from __future__ import annotations

from datetime import date
from html import escape

from .models import GROUP_LABELS, GROUP_ORDER, Item
from .relevance import Subscriber

DISCLAIMER = ("This digest is an automated summary of public sources, for information only. "
              "It is not legal advice. Always read the linked source before acting.")


def _days_phrase(target: date, today: date) -> str:
    n = (target - today).days
    if n > 1:
        return f"in {n} days"
    if n == 1:
        return "tomorrow"
    if n == 0:
        return "today"
    return "in force"


def _fmt(d: str | None) -> str:
    if not d:
        return ""
    try:
        return date.fromisoformat(d[:10]).strftime("%d %b %Y").lstrip("0")
    except ValueError:
        return d


def _grouped(items: list[Item]) -> list[tuple[str, list[Item]]]:
    out = []
    for g in GROUP_ORDER:
        its = [i for i in items if i.group == g]
        its.sort(key=lambda i: i.date or "", reverse=True)
        if its:
            out.append((g, its))
    return out


def _meta(item: Item, sub: Subscriber) -> str:
    bits = [item.source_name]
    if item.date:
        bits.append(_fmt(item.date))
    bits.append(", ".join(item.commodities) if item.commodities else "all commodities")
    hits = sub.code_hits(item)
    if hits:
        bits.append("mentions your code " + ", ".join(hits))
    return " · ".join(bits)


def _health_lines(health: dict) -> tuple[list[str], list[str]]:
    problems, notes = [], []
    for key, h in sorted(health.items()):
        if h.get("consecutive_failures"):
            manual = f" Last checked by hand on {_fmt(h['last_manual'])}." if h.get("last_manual") else ""
            since = f"not checked since {_fmt(h['last_ok'])}" if h.get("last_ok") else "could not be checked automatically"
            problems.append(f"{h.get('name', key)}: {since} "
                            f"({h.get('last_error', 'error')}).{manual} Check manually: {h.get('url', '')}")
        elif h.get("failed_days"):
            d = len(h["failed_days"])
            notes.append(f"{h.get('name', key)}: failed on {d} day{'s' if d != 1 else ''} this period, working again now.")
        for n in h.get("notes", []) or []:
            if not n.startswith("Baseline recorded"):
                notes.append(f"{h.get('name', key)}: {n}")
    return problems, notes


def render(items: list[Item], sub: Subscriber, cfg: dict, health: dict,
           today: date, period_start: str | None, hidden: list[Item] | None = None) -> tuple[str, str, str]:
    """Returns (subject, markdown, html). `hidden`: items filtered out for this subscriber, listed by title."""
    hidden = hidden or []
    code_notes = sub.code_notes(today)
    title = cfg["digest"].get("title", "Regulatory digest")
    key_dates = cfg.get("profile", {}).get("key_dates", []) or []
    any_ai = any(i.summary_by_ai for i in items)
    groups = _grouped(items)
    problems, notes = _health_lines(health)
    n = len(items)
    subject = f"{title}: {n} update{'s' if n != 1 else ''} ({_fmt(today.isoformat())})"
    period = f"{_fmt(period_start)} – {_fmt(today.isoformat())}" if period_start else _fmt(today.isoformat())
    filt = ""
    if sub.personalised:
        filt = (f"Filtered for your CN codes {', '.join(sub.cn_codes)} "
                f"({', '.join(sub.commodities) or 'no EUDR commodity matched'}), "
                "plus changes that apply to all commodities.")

    # ---------------- Markdown ----------------
    md = [f"# {title}", f"*{period}*", ""]
    if filt:
        md += [f"_{filt}_", ""]
    md += [f"> Your codes: {cn}\n" for cn in code_notes]
    if key_dates:
        md.append("**Key dates**")
        for kd in key_dates:
            d = date.fromisoformat(str(kd["date"]))
            md.append(f"- **{_fmt(d.isoformat())}** ({_days_phrase(d, today)}): {kd['label']}")
        md.append("")
    if not items:
        md += ["No relevant changes were found this period. All monitored sources are listed below.", ""]
    else:
        md.append("**At a glance:** " + "; ".join(f"{GROUP_LABELS[g]}: {len(its)}" for g, its in groups))
        md.append("")
    for g, its in groups:
        md.append(f"## {GROUP_LABELS[g]}")
        for it in its:
            md.append(f"### [{it.title}]({it.url})")
            md.append(f"*{_meta(it, sub)}*  ")
            if it.summary:
                md.append(it.summary.replace("\n", "  \n"))
            md.append("")
    if hidden:
        md.append("## Also published, for other commodities")
        md += [f"- [{it.title}]({it.url}) ({', '.join(it.commodities)})" for it in hidden] + [""]
    md.append("## Monitoring status")
    if problems:
        md += [f"- ⚠️ {p}" for p in problems]
    md += [f"- {nt}" for nt in notes]
    ok = sorted(h.get("name", k) for k, h in health.items() if not h.get("consecutive_failures"))
    if ok:
        md.append(f"- Checked without problems: {', '.join(ok)}.")
    md += ["", "---", f"*{DISCLAIMER}" + (" Summaries are AI-generated from the source text." if any_ai else "") + "*"]
    markdown = "\n".join(md)

    # ---------------- HTML (inline styles for email clients) ----------------
    css_body = "font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:#1f2933;line-height:1.5;margin:0;padding:0;background:#f5f6f4"
    h = [f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
         f"<title>{escape(subject)}</title></head><body style=\"{css_body}\">",
         '<div style="max-width:680px;margin:0 auto;padding:24px 20px;background:#ffffff">',
         f'<h1 style="font-size:22px;margin:0 0 4px;color:#1d4d2b">{escape(title)}</h1>',
         f'<div style="color:#5f6b76;font-size:14px;margin-bottom:12px">{escape(period)}</div>']
    if filt:
        h.append(f'<div style="font-size:13px;color:#5f6b76;margin-bottom:12px"><em>{escape(filt)}</em></div>')
    for cn in code_notes:
        h.append(f'<div style="font-size:13px;background:#fff7e6;padding:8px 12px;margin-bottom:8px"><strong>Your codes:</strong> {escape(cn)}</div>')
    if key_dates:
        h.append('<div style="background:#eef5ef;border-left:4px solid #2f6b3f;padding:10px 14px;margin:12px 0 18px;font-size:14px">'
                 '<strong>Key dates</strong><ul style="margin:6px 0 0;padding-left:18px">')
        for kd in key_dates:
            d = date.fromisoformat(str(kd["date"]))
            h.append(f"<li><strong>{_fmt(d.isoformat())}</strong> ({_days_phrase(d, today)}): {escape(kd['label'])}</li>")
        h.append("</ul></div>")
    if not items:
        h.append('<p style="font-size:15px">No relevant changes were found this period. All monitored sources are listed below.</p>')
    else:
        h.append('<p style="font-size:14px;color:#3d4852"><strong>At a glance:</strong> '
                 + escape("; ".join(f"{GROUP_LABELS[g]}: {len(its)}" for g, its in groups)) + "</p>")
    for g, its in groups:
        h.append(f'<h2 style="font-size:17px;margin:22px 0 8px;padding-bottom:4px;border-bottom:1px solid #d9dfd9;color:#1d4d2b">{escape(GROUP_LABELS[g])}</h2>')
        for it in its:
            h.append('<div style="margin:0 0 16px">'
                     f'<a href="{escape(it.url, quote=True)}" style="font-size:15px;font-weight:600;color:#1a5fb4;text-decoration:none">{escape(it.title)}</a>'
                     f'<div style="font-size:12px;color:#6b7680;margin:2px 0 4px">{escape(_meta(it, sub))}</div>')
            if it.summary:
                h.append(f'<div style="font-size:14px;white-space:pre-line">{escape(it.summary)}</div>')
            h.append("</div>")
    if hidden:
        h.append('<h2 style="font-size:15px;margin:26px 0 6px;color:#3d4852">Also published, for other commodities</h2><ul style="font-size:13px;padding-left:18px">')
        h += [f'<li><a href="{escape(it.url, quote=True)}" style="color:#1a5fb4">{escape(it.title)}</a> ({escape(", ".join(it.commodities))})</li>' for it in hidden]
        h.append("</ul>")
    h.append('<h2 style="font-size:15px;margin:26px 0 6px;color:#3d4852">Monitoring status</h2><ul style="font-size:13px;color:#3d4852;padding-left:18px">')
    for p in problems:
        h.append(f'<li style="color:#9a3412">⚠️ {escape(p)}</li>')
    for nt in notes:
        h.append(f"<li>{escape(nt)}</li>")
    if ok:
        h.append(f"<li>Checked without problems: {escape(', '.join(ok))}.</li>")
    h.append("</ul>")
    h.append(f'<p style="font-size:12px;color:#6b7680;border-top:1px solid #e3e7e3;padding-top:10px;margin-top:20px">{escape(DISCLAIMER)}'
             + (" Summaries are AI-generated from the source text." if any_ai else "") + "</p></div></body></html>")
    return subject, markdown, "\n".join(h)
