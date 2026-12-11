# Changelog

All notable changes to rivalradar are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Optional bring-your-own-key AI briefing: `rivalradar diff --explain`
  (aliases `--summarise` / `--summarize`) adds a "what changed and why it
  might matter" briefing above the full diff, or a `"briefing"` field in
  JSON. Env-only config (`RIVALRADAR_LLM_API_KEY`, falling back to
  `OPENAI_API_KEY`; `RIVALRADAR_LLM_BASE_URL`; `RIVALRADAR_LLM_MODEL`),
  any OpenAI-compatible endpoint over stdlib `urllib`, keyless local Ollama
  included. Only the diff digest is sent. The core is unchanged and stays
  free with no key: nothing configured, no changes, or a model error all
  leave the full diff and exit code exactly as before. Tested offline with
  a fake transport.

## [0.1.0] - 2026-12-11

### Added

- `rivalradar` CLI: `init`, `snapshot`, `diff` / `report`, `history`.
- TOML config: rivals with sitemaps, RSS/Atom feeds, watched pages and
  keywords; honest User-Agent, per-host rate limit, timeout, sitemap cap.
- Polite fetch layer: robots.txt always respected (cached per origin,
  `Crawl-delay` honoured upward), conditional requests via
  ETag/Last-Modified, 429/503 host back-off, explicit skip reasons.
- Parsers: sitemap and sitemap index (bounded), RSS 2.0 and Atom, HTML
  page snapshots (title, meta description, H1/H2, normalised visible text,
  price-like tokens).
- SQLite store: runs, per-rival JSON snapshots with SHA-256 content hashes,
  HTTP conditional-request cache.
- Diff engine: new/removed sitemap URLs, new feed items, title/meta/heading
  changes, word-level text change ratio, price-token changes, keyword
  appearances/disappearances, missing-page reporting — ordered pricing
  first, housekeeping last. Markdown and JSON reports.
- Offline demo (`examples/demo.py`) with a fixture competitor, cron and
  GitHub Actions scheduling examples, and an Agent Skill
  (`skills/rivalradar/SKILL.md`).
- Offline test suite (parsers, diff, store, config, robots refusal,
  conditional requests, back-off, CLI).
