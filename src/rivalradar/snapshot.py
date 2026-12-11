"""Collect one snapshot payload per rival, using the polite Fetcher."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import asdict

from .config import Config, Rival
from .fetch import Fetcher
from .parsers import parse_feed, parse_page, parse_sitemap


def _collect_sitemap(fetcher: Fetcher, url: str, budget: list[int],
                     urls: list[str], skips: list[dict], seen: set[str]) -> None:
    """Fetch a sitemap, following an index one level at a time until the
    per-rival budget runs out. ``budget`` is a one-item list used as a counter."""
    if url in seen:
        return
    seen.add(url)
    if budget[0] <= 0:
        skips.append({"url": url, "reason": "sitemap budget for this rival exhausted (max_sitemaps_per_rival)"})
        return
    budget[0] -= 1
    result = fetcher.fetch(url)
    if not result.ok:
        skips.append({"url": url, "reason": result.skip_reason or "fetch failed"})
        return
    try:
        parsed = parse_sitemap(result.body)
    except ET.ParseError as exc:
        skips.append({"url": url, "reason": f"not valid sitemap XML: {exc}"})
        return
    urls.extend(parsed.urls)
    for child in parsed.child_sitemaps:
        _collect_sitemap(fetcher, child, budget, urls, skips, seen)


def snapshot_rival(fetcher: Fetcher, rival: Rival, max_sitemaps: int = 20) -> dict:
    urls: list[str] = []
    feed_items: list[dict] = []
    pages: dict[str, dict] = {}
    skips: list[dict] = []

    budget = [max_sitemaps]
    seen: set[str] = set()
    for sitemap_url in rival.sitemaps:
        _collect_sitemap(fetcher, sitemap_url, budget, urls, skips, seen)

    seen_item_ids: set[str] = set()
    for feed_url in rival.feeds:
        result = fetcher.fetch(feed_url)
        if not result.ok:
            skips.append({"url": feed_url, "reason": result.skip_reason or "fetch failed"})
            continue
        try:
            items = parse_feed(result.body)
        except ET.ParseError as exc:
            skips.append({"url": feed_url, "reason": f"not valid RSS/Atom XML: {exc}"})
            continue
        for item in items:
            if item.id not in seen_item_ids:
                seen_item_ids.add(item.id)
                feed_items.append(asdict(item))

    for page_url in rival.pages:
        result = fetcher.fetch(page_url)
        if not result.ok:
            skips.append({"url": page_url, "reason": result.skip_reason or "fetch failed"})
            continue
        pages[page_url] = parse_page(page_url, result.body).to_dict()

    return {
        "urls": sorted(set(urls)),
        "feed_items": feed_items,
        "pages": pages,
        "keywords": rival.keywords,
        "skips": skips,
    }


def snapshot_all(config: Config, fetcher: Fetcher) -> dict[str, dict]:
    return {
        rival.name: snapshot_rival(fetcher, rival, config.max_sitemaps_per_rival)
        for rival in config.rivals
    }
