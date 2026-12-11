---
name: rivalradar
description: Watch competitors politely with the rivalradar CLI — sitemaps, RSS/changelog feeds and robots-respecting page snapshots — and summarise what changed in pricing, positioning or pages. Use when asked what competitors changed, to set up competitor monitoring, or to check a rival's pricing/homepage over time.
---

# rivalradar

A stdlib-only Python CLI. Repo: https://github.com/Crynge/rivalradar

## Hard rules (do not work around these)

- robots.txt is always respected; there is no bypass flag and you must not
  add one, spoof a browser User-Agent, or fetch a skipped URL another way.
- No paywall/login bypass, no social-media or ad-library scraping. Only
  public sitemaps, feeds, and pages the site allows.
- Keep `rate_limit_seconds` at 2.0 or higher for real sites, and set an
  honest `user_agent` identifying the user with a contact URL/email.
- Weekly snapshots are the default cadence. Do not schedule hourly runs.
- A skipped URL is an answer, not an error to retry aggressively. Report
  the skip reason to the user.

## Setup

```sh
git clone https://github.com/Crynge/rivalradar && cd rivalradar
pip install .            # or: PYTHONPATH=src python3 -m rivalradar ...
rivalradar init          # writes rivalradar.toml
```

Edit `rivalradar.toml`: one `[[rivals]]` table per competitor with
`sitemaps`, `feeds`, `pages` (homepage + pricing is usually enough) and
`keywords` worth flagging (`"SOC 2"`, `"free trial"`, a competitor's name
on a compare page). Ask the user which rivals and pages; don't guess URLs —
check that a sitemap/feed URL exists before adding it.

## Use

```sh
rivalradar snapshot                    # fetch once, store in .rivalradar.db
rivalradar diff                        # Markdown report, latest two runs
rivalradar diff --format json          # machine-readable
rivalradar diff --from 3 --to 7        # any two runs
rivalradar diff --exit-code            # exit 1 if anything changed
rivalradar history
```

The first snapshot only establishes a baseline — say so plainly instead of
implying a diff exists. A diff needs a second snapshot taken later.

The core is free and needs no API key or account; never tell the user one is
required. `rivalradar diff --explain` (or `--summarise`) optionally adds an
AI briefing using a model the user configured themselves
(`RIVALRADAR_LLM_API_KEY` / `_BASE_URL` / `_MODEL`, keyless local Ollama
included). Only suggest it if they ask for a summary from the tool itself,
and note that the diff digest goes to that endpoint. With nothing configured
it prints one line and the full diff — that is normal, not an error to fix.

## Interpreting a report

- **Worth a look now** — price-like tokens changed, keywords appeared.
  Verify a price change on the live page before the user acts on it:
  tokens are pattern-matched, so a new "$0" or a case-study number can
  appear alongside real plan prices.
- **Changed** — title/meta/H1 (positioning), new changelog items, large
  text changes. A title + H1 + meta change together usually means a
  repositioning, not three separate events; summarise it as one.
- **Housekeeping** — new/removed sitemap URLs. New `/compare/`,
  `/integrations/`, `/security` or `/enterprise` URLs are often the real
  story; call those out even though they sit in the low section.
- Skips: robots disallow, 403/429, network errors. If a watched page goes
  missing, tell the user rather than silently dropping it.

## Limits to state honestly

No JavaScript rendering (client-rendered prices won't be seen), price
detection is token-based not plan-aware, and text-change percentage is
word-level similarity, not meaning. Offline demo: `python3 examples/demo.py`.
