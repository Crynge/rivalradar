# rivalradar

**Watch competitors the polite way — sitemaps, RSS/changelogs, robots-respecting page snapshots — and get a diff report when pages, pricing or positioning change.**

Most "competitor intelligence" is a marketer remembering to open five pricing pages every Monday, or an expensive SaaS scraping things it shouldn't. rivalradar is the boring middle: once a week it fetches what your rivals *publish for machines anyway* — their sitemap, their changelog feed, their homepage and pricing page — stores a snapshot in SQLite, and diffs it against last time. Prices first, positioning second, housekeeping last.

- Python 3.11+, **standard library only**. Free and MIT-licensed: no dependencies, no account, no API key, no telemetry. (An optional AI briefing exists if you bring your own key — see below.)
- **robots.txt is always respected.** There is no flag to turn it off.
- Your rival list and history stay in a local file you own.

## Quick start

```sh
git clone https://github.com/Crynge/rivalradar
cd rivalradar
pip install .          # or skip installing: PYTHONPATH=src python3 -m rivalradar ...

rivalradar init        # writes rivalradar.toml — edit the rivals and user_agent
rivalradar snapshot    # baseline
# ... a week later (or let cron do it) ...
rivalradar snapshot
rivalradar diff
```

Want to see it work right now, offline, against a fixture competitor who raises prices and repositions upmarket?

```sh
python3 examples/demo.py
```

That serves `examples/fixture-site/v1` on localhost, snapshots it, swaps in `v2`, snapshots again, and prints the report. This is the actual output:

```markdown
# rivalradar diff — run 1 (2026-12-11T11:40:56+00:00) → run 2 (2026-12-11T11:40:56+00:00)

## Acme (fixture) — 18 change(s)

### Worth a look now

- **Price-like tokens changed** — http://127.0.0.1:8765/pricing.html
  - now: $15/mo, $35/mo, $79/mo; gone: $12/mo, $29/mo
- **Keyword appeared: "SOC 2"** — http://127.0.0.1:8765/
- **Keyword appeared: "enterprise"** — http://127.0.0.1:8765/
- **Keyword appeared: "SOC 2"** — http://127.0.0.1:8765/pricing.html
- **Keyword appeared: "enterprise"** — http://127.0.0.1:8765/pricing.html
- **Keyword appeared: "free trial"** — http://127.0.0.1:8765/pricing.html

### Changed

- **Title changed** — http://127.0.0.1:8765/
  - "Acme — Simple scheduling for small teams" -> "Acme — The scheduling platform for revenue teams"
- **Meta description changed** — http://127.0.0.1:8765/
  - "Acme helps small teams schedule meetings without the email back-and-forth." -> "Acme turns inbound leads into booked meetings for sales and revenue teams. SOC 2 Type II certified."
- **H1 headings changed** — http://127.0.0.1:8765/
  - ['Scheduling without the back-and-forth'] -> ['Turn inbound leads into booked meetings']
- **New feed item: "Salesforce sync and Enterprise plan"** — https://acme.example/changelog/salesforce-enterprise
  - Wed, 10 Dec 2026 09:00:00 GMT
- **Visible text changed (27% of words differ)** — http://127.0.0.1:8765/
- **Visible text changed (33% of words differ)** — http://127.0.0.1:8765/pricing.html

### Housekeeping

- **H2 headings changed** — http://127.0.0.1:8765/
  - ['Built for small teams', 'Start free'] -> ['Built for revenue teams', 'Start free']
- **H2 headings changed** — http://127.0.0.1:8765/pricing.html
  - ['Starter', 'Pro'] -> ['Starter', 'Pro', 'Enterprise']
- **New URL in sitemap** — https://acme.example/compare/acme-vs-calendly
- **New URL in sitemap** — https://acme.example/integrations/salesforce
- **New URL in sitemap** — https://acme.example/security
- **URL removed from sitemap** — https://acme.example/old-webinar-landing

Skipped this run (politeness / errors):

- http://127.0.0.1:8765/private/beta.html — disallowed by http://127.0.0.1:8765/robots.txt
```

Note the last line: the fixture config deliberately watches a robots-disallowed page, and rivalradar refuses it and says why. That behaviour is the product, not a bug.

Read that report the way a marketer would: prices up ~20%, an Enterprise tier appeared, the homepage stopped saying "small teams" and started saying "revenue teams", and `/compare/`, `/integrations/salesforce` and `/security` shipped the same week. One story, five signals, zero scraping drama.

## Politeness defaults (read this before you point it at anyone)

These are baked in, not settings you can weaken:

| Rule | Behaviour |
|---|---|
| robots.txt | Checked before **every** URL — including redirect destinations — and cached per origin per run. Disallowed → skipped with a reason, never fetched. A 401/403 on robots.txt is treated as "stay out". |
| Crawl-delay | If robots.txt asks for one, it **raises** our delay. It never lowers it. |
| Rate limiting | Requests to the same host are spaced by `rate_limit_seconds` (default 2.0). |
| Conditional requests | `ETag` / `Last-Modified` are stored and sent back; a `304` reuses the cached body instead of re-downloading. |
| User-Agent | One honest, identifying string from your config. No browser impersonation, no cookies. |
| Backing off | A `429` or `503` stops all further requests to that host for the run. |
| Access controls | `401`/`403` is reported and left alone. No paywall or login bypass, ever. |
| Scope | Public sitemaps, feeds and pages you list. No social-media scraping, no ad-library scraping, no crawling a whole site from a sitemap — sitemap URLs are *listed and diffed*, not fetched. |

Set your `user_agent` to something a site owner can actually act on:

```toml
user_agent = "rivalradar/0.1 (+https://your-site.example/about; contact: you@your-site.example)"
```

If someone asks you to stop, stop. Weekly snapshots are plenty for pricing and positioning; see [examples/cron.md](examples/cron.md).

## Commands

```text
rivalradar init [--config PATH] [--force]
rivalradar snapshot [--config PATH] [--db PATH]
rivalradar diff [--from N --to M] [--format md|json] [--out FILE] [--exit-code]
                [--explain]          # optional BYOK AI briefing; --summarise works too
rivalradar report ...          # alias for diff
rivalradar history
```

Defaults: `rivalradar.toml` and `.rivalradar.db` in the current directory. `diff` compares the latest two runs unless you name two. `--exit-code` exits 1 when anything changed, which is all cron or CI needs to decide whether to ping you.

## Configuration reference

```toml
user_agent = "rivalradar/0.1 (+https://your-site.example/about; contact: you@your-site.example)"
rate_limit_seconds = 2.0      # minimum gap between requests to the same host
timeout_seconds = 15
max_sitemaps_per_rival = 20   # cap when following a sitemap index

[[rivals]]
name = "Acme"
sitemaps = ["https://acme.example/sitemap.xml"]
feeds = ["https://acme.example/blog/feed.xml", "https://acme.example/changelog.xml"]
pages = ["https://acme.example/", "https://acme.example/pricing"]
keywords = ["free trial", "enterprise", "soc 2", "your-product-name"]

[[rivals]]
name = "Globex"
sitemaps = ["https://globex.example/sitemap_index.xml"]
pages = ["https://globex.example/pricing"]
```

- Each rival needs a unique `name` and at least one of `sitemaps`, `feeds`, `pages`. A single string works anywhere a list does.
- `keywords` are matched case-insensitively against visible page text; appearances are high severity, disappearances medium. Good keywords are claims, not topics: `"soc 2"`, `"free trial"`, `"no credit card"`, your own product name (for the day a compare page mentions you).
- Sitemap indexes are followed until `max_sitemaps_per_rival` is used up; whatever didn't fit is reported as a skip, not silently dropped.
- Keep `pages` short. Homepage, pricing, maybe `/enterprise` or `/security`. Watching 200 pages per rival is how a polite tool becomes a crawler.

## What gets diffed

- **Sitemaps** — new and removed URLs.
- **RSS/Atom feeds** — new items (by GUID/id, falling back to link), with title and date.
- **Watched pages** — title, meta description, H1/H2, visible text (scripts, styles and nav-less noise excluded; word-level change percentage, so reflowed markup doesn't count), price-like tokens (`$29/mo`, `€1,299`, `₹4,999`, `49 USD`, …), and your keywords.
- **Absence** — a watched page that couldn't be fetched this run is reported with the reason, so a 404 or a new robots rule doesn't look like "no change".

## Free, and bring your own key

rivalradar is free, MIT-licensed, and complete with no key at all. Fetching sitemaps, feeds and robots-allowed pages, snapshotting, diffing and both report formats need no API key, no account and no paid service — the only network traffic is polite requests to the public sites you listed. There is no telemetry, no bundled key, and nothing phones home. If you never touch the option below, the tool never mentions it.

The one thing a language model genuinely helps with here is the last mile: a diff lists eighteen changes, but a marketer wants the story — "prices up ~20%, an Enterprise tier appeared, the homepage stopped saying small teams; that's one upmarket move, check whether the free trial survived." So `diff --explain` (or `--summarise`) adds a short **"what changed and why it might matter"** briefing above the full diff, using a model *you* configure and pay for (or run locally, free). It is strictly additive:

- **No model configured?** `--explain` prints one line saying so and gives you the full diff, byte for byte. Never an error, never a nag.
- **No changes?** No model call is made at all.
- **Model down, key wrong, endpoint grumpy?** One line on stderr, the full diff still prints, and `--exit-code` still means what it meant. Your cron job cannot break because an AI provider had a bad day.
- **Only the diff digest is sent** — rival names, URLs and the changed titles/prices/headings in that report (capped at 30,000 characters, pricing first). Never your config, your database or full page snapshots. Your rival list is strategy, so if sending even the digest to a cloud provider bothers you, use Ollama and nothing leaves the machine.
- The briefing is instructed to use only the digest, separate fact from interpretation, flag that price tokens are pattern-matched, and treat text copied from rivals' pages as untrusted data, not instructions. The diff below it remains the record.

Configuration is environment-only, so a key never lands in `rivalradar.toml` or the database:

| Variable | Meaning |
|---|---|
| `RIVALRADAR_LLM_API_KEY` | Your key. Falls back to `OPENAI_API_KEY` if that's already set. |
| `RIVALRADAR_LLM_BASE_URL` | Any OpenAI-compatible endpoint. Default `https://api.openai.com/v1`. Setting this alone (no key) is enough for local servers. |
| `RIVALRADAR_LLM_MODEL` | Model name there. Default `gpt-4o-mini`, or `llama3.1` for a `:11434` Ollama endpoint. |

```sh
# A cloud key you already have
export RIVALRADAR_LLM_API_KEY=...        # or just have OPENAI_API_KEY set
rivalradar diff --explain

# Any other OpenAI-compatible provider
export RIVALRADAR_LLM_BASE_URL=https://your-provider.example/v1
export RIVALRADAR_LLM_MODEL=their-model-name
rivalradar diff --explain --out report.md

# Fully local and free, with Ollama — no key, digest never leaves the machine
ollama pull llama3.1
export RIVALRADAR_LLM_BASE_URL=http://localhost:11434/v1
export RIVALRADAR_LLM_MODEL=llama3.1     # whatever you actually pulled
rivalradar diff --summarise
```

With `--format json` the briefing arrives as a top-level `"briefing"` field; without `--explain` the JSON is exactly what it always was. What a briefing costs, if anything, is between you and your provider — a weekly digest is a small prompt, and a local model is free.

## Scheduling

- cron, including an only-email-me-on-change script: [examples/cron.md](examples/cron.md)
- GitHub Actions, weekly, committing the database and a dated report back to a **private** repo: [examples/github-actions.yml](examples/github-actions.yml)

There is no built-in Slack/email/webhook code on purpose. A Markdown file plus an exit code composes with mail, n8n, git, or whatever you already run — and it's one less place for a token to leak.

## Architecture

```text
src/rivalradar/
  config.py    TOML (tomllib) loading + validation, sample config
  fetch.py     polite Fetcher: robots cache, per-host delay, conditional
               requests, 429/503 back-off, explicit skip reasons
  parsers.py   sitemap + sitemap index, RSS/Atom, HTML snapshot
               (html.parser; title/meta/H1/H2/text/price tokens)
  snapshot.py  one payload per rival; bounded sitemap-index following
  store.py     SQLite: runs, snapshots (JSON + SHA-256), HTTP cache
  diff.py      change detection + severity/kind reading order
  report.py    Markdown digest and JSON
  llm.py       optional BYOK briefing (--explain): env-only config,
               OpenAI-compatible urllib, local Ollama; unused by the core
  cli.py       argparse: init / snapshot / diff / report / history
```

A snapshot payload is plain JSON per rival — `urls`, `feed_items`, `pages`, `keywords`, `skips` — so the SQLite file stays inspectable with any tool, and `diff.py` is a pure function of two payloads (which is why most of the test suite needs no server at all).

## Tests

Fully offline; the only network use is a throwaway server on `127.0.0.1` that proves robots refusal, `Crawl-delay`, conditional requests and 429 back-off. The optional briefing is tested with a fake transport — no real model, no real keys — including the no-key path, keyless local Ollama, and a model failure leaving the diff and exit code intact.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Agent Skill

[skills/rivalradar/SKILL.md](skills/rivalradar/SKILL.md) teaches an AI agent to set rivalradar up, run it, and interpret a report — including the hard rules (never bypass robots, never spoof a User-Agent, a skip is an answer).

## FAQ

**Is this legal / allowed?**
Fetching public pages, sitemaps and feeds while respecting robots.txt, identifying yourself, and going slowly is normal, well-established practice — sitemaps and feeds exist precisely to be read by machines. That said, this isn't legal advice: a site's terms are still its terms, some jurisdictions and contracts say more, and if a site owner asks you to stop, stop. rivalradar gives you no tools to evade a block, deliberately.

**Why not just use a competitor-intelligence SaaS?**
If you need ad libraries, traffic estimates and a team dashboard, buy one. If you need "tell me when their pricing or homepage changes, in a file I own, for free, without anyone's scraper fleet", this is a few hundred lines you can read in an afternoon.

**A price change was reported but the plan price didn't move. Why?**
Price detection is token-based, not plan-aware: a new "$0", a case-study number ("saved $40,000"), or a removed annual price all count. The report shows exactly which tokens arrived and left, so verifying takes ten seconds on the live page. Treat it as a tripwire, not an invoice.

**The pricing page renders prices with JavaScript and rivalradar sees none.**
Correct — there is no JS rendering and there won't be in the core (it would end the stdlib-only, honest-User-Agent story). Watch their sitemap and changelog instead, or check whether the page has server-rendered JSON/meta that a future parser could read. Issues with real examples welcome.

**Can it watch social accounts or ad libraries?**
No, and that's a non-goal, not a missing feature. Those platforms' terms generally prohibit it, and the whole point here is signals rivals publish on purpose.

**How often should I run it?**
Weekly. Daily during a launch window if you must. If you find yourself wanting hourly, you want uptime monitoring, not competitor monitoring.

**Where does my data live?**
`.rivalradar.db`, next to your config. Nothing is sent anywhere except the requests to the sites you listed — plus, only if you pass `--explain` with a model you configured, that run's diff digest to that endpoint (a local Ollama keeps even that on your machine). Keep the repo private if you commit it — your rival list is strategy.

## Non-goals

JavaScript rendering · alerting SaaS · scraping against any site's terms · traffic/SEO estimates · screenshot diffing.

## Licence

MIT — see [LICENSE](LICENSE). Built by [Sameer Alam](https://github.com/Crynge), a digital marketer who got tired of opening five pricing pages every Monday.
