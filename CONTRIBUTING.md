# Contributing

Thanks for looking. rivalradar is small on purpose; contributions that keep
it that way are the easiest to merge.

## Ground rules

1. **Politeness is the product.** No PR that bypasses robots.txt, spoofs a
   browser User-Agent, evades a 403/429, gets past a login or paywall, or
   scrapes social/ad platforms will be merged — however optional or
   off-by-default it is.
2. **Standard library only.** Python 3.11+, zero dependencies. If a feature
   seems to need a dependency, open an issue first; usually it needs a
   smaller feature.
3. **Offline tests.** Tests may use a throwaway `127.0.0.1` server or
   fixtures, never a real site. New parsers/diff rules need tests.

## Running things

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 examples/demo.py
```

## Good first contributions

- Price-token patterns for currencies/formats the regex misses (with tests).
- Feed quirks from real generators (anonymised fixture, please).
- Report wording: if a change line confused you, it will confuse others.
- Sitemap variants: gzip sitemaps, text sitemaps, `lastmod`-aware diffs.

## Issues

Include the shape of the input (an anonymised sitemap/feed/HTML snippet
beats a live URL), what rivalradar reported, and what you expected. Please
don't paste a real rival list or snapshot database into a public issue.
