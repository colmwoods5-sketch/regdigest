# Irish EUDR Digest bot

This application is a bot that watches Irish, EU and Northern Ireland sources for changes relevant to the
**EU Deforestation Regulation (EUDR)** and sends a weekly digest. Each subscriber can get
a version filtered by the customs (CN) codes of the products they deal in.

It checks sources **every day** (EUR-Lex feeds only hold about a week of documents) and
sends the digest **once a week** (Monday by default).

## What it monitors

| Source | How | What it catches |
|---|---|---|
| EUR-Lex: Official Journal L and C series, Commission proposals | RSS feeds, keyword filter, then the full act text | Amendments, delegated/implementing acts, Commission notices and guidance |
| Commission EUDR guidance pages | Page diff | Quiet edits to FAQs and guidance |
| Oireachtas Bills | Open-data API | Each stage of any matching Bill; flags that the *Deforestation and Forest Degradation Bill* is still awaited |
| Irish Statute Book | Statutory instruments list | New SIs whose titles match (e.g. commencement or penalty regulations) |
| Revenue eCustoms notifications | Reads each new PDF | Customs procedures for EUDR (e.g. Notification 30/2026) |
| DAFM EUDR page (gov.ie) | Page diff | Competent authority updates *(see note below)* |
| GOV.UK Northern Ireland EUDR guidance | Content API change notes | Every published change, with its official change note |

**About the DAFM page:** gov.ie blocked requests from the cloud machine I tested on (HTTP 403).
It may work from your laptop or from GitHub. If not, the digest prints a ⚠️ line asking you to
check it by hand. Any source that fails is reported the same way, and one failure never stops the
rest.

## Quick start on your Windows laptop

```powershell
cd regdigest
py -m pip install -r requirements.txt
py -m regdigest check                  # tests every source, changes nothing
py -m regdigest run --force-digest     # first run: backfills 45 days, writes a digest now
```

Digests appear in `output\<date>\digest-<subscriber>.html` (open in a browser) and `.md`.
After that, `py -m regdigest run` does the daily check and builds the digest on Mondays.

On the first run, page watchers only record a baseline. Page changes are reported from the
second run on.

## Run it automatically, free, on GitHub Actions

1. Create a **private** GitHub repository and push this folder to it.
2. In the repo go to *Settings → Secrets and variables → Actions* and add, as needed:
   - `ANTHROPIC_API_KEY`: optional; turns on plain-English AI summaries (see below)
   - `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`: optional; for email.
     For Gmail: host `smtp.gmail.com`, port `587`, and an *app password*, not your normal password.
3. The workflow in `.github/workflows/digest.yml` runs daily at 06:23 UTC. It commits `state/`
   and `output/` back to the repo, so the history of every digest is kept there.
4. To send one immediately: *Actions → EUDR digest → Run workflow → tick "Send the digest now"*.

## Subscribers and CN-code filtering

Edit `subscribers.yaml`:

```yaml
subscribers:
  - name: All items
    slug: all
  - name: Furniture & bedding importer
    slug: furniture-bedding
    cn_codes: ["9403 50", "9401", "4008"]
    email: someone@example.com
```

A subscriber with codes gets three kinds of item:
- items about their commodities (e.g. wood, rubber)
- items that mention their exact codes (flagged "mentions your code 9403 50")
- every item that applies to all commodities

A subscriber without codes gets everything. Code-to-commodity routing is in `regdigest/annex.py`.
It's a simplified routing table, **not** a scope ruling: whether a product is in scope depends on
the exact Annex I wording as amended.

## AI summaries (optional)

With `ANTHROPIC_API_KEY` set, each new item gets a 2–3 sentence summary written by Claude
**from the source text only**. The default model is `claude-haiku-5-5`, capped at 40 summaries
per run in `config.yaml`. That's a few cents a week at most. Without a key, the bot uses a cleaned
extract of the source instead. Either way, every item links to its primary source, and the footer
says the digest is not legal advice.

## Adding a niche

Everything niche-specific lives in the config: keywords, key dates and which sources to watch.
`config.mica.example.yaml` shows a second niche (MiCA / crypto firms, including the Central Bank's
MiCAR page) with its own state and output folders:

```powershell
py -m regdigest run --config config.mica.example.yaml --subscribers none --force-digest
```

Source types available: `eurlex_rss`, `page_watch` (any web page), `oireachtas`, `eisb`,
`revenue_ecustoms`, `govuk`. A `page_watch` entry is the quickest way to add a regulator's page.

## Commands

```
py -m regdigest check                 test all sources, change nothing
py -m regdigest collect               check sources, store new items
py -m regdigest digest                build and send the digest from stored items
py -m regdigest run [--force-digest]  collect, then digest if due
  options: --config FILE  --subscribers FILE  --no-email  --only KEY [KEY...]  -v
```

## Tests

```
py -m pip install pytest
py -m pytest
```

The tests use saved copies of real responses (EUR-Lex feed and act, Revenue PDF, Oireachtas API,
eISB, GOV.UK), so they run offline.

## Ideas for next steps

- **Iris Oifigiúil** (Tuesday/Friday PDFs) for SIs before they reach the eISB
- Sibling regimes for the same readers: the Forced Labour Regulation, Ecodesign/ESPR, packaging
  rules, CBAM (add their CELEX numbers and keywords as extra profiles)
- A signup page and a newsletter tool (e.g. Buttondown) for paid subscribers
