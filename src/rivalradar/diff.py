"""Diff engine: compare two rival payloads, emit ordered changes.

A payload looks like::

    {"urls": [...], "feed_items": [{id,title,link,published}, ...],
     "pages": {url: {title, meta_description, h1, h2, text, prices}},
     "keywords": [...], "skips": [{url, reason}, ...]}

Severity is a reading order, not a score: pricing and positioning first,
then titles/meta/headings, then new content, then housekeeping.
"""

from __future__ import annotations

import difflib
from dataclasses import asdict, dataclass

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
KIND_ORDER = {"price": 0, "keyword": 1, "page_missing": 2, "title": 3, "meta": 4,
              "heading": 5, "feed": 6, "text": 7, "url_new": 8, "url_removed": 9}


@dataclass
class Change:
    severity: str   # high | medium | low
    kind: str       # price, keyword, title, meta, heading, text, feed, url_new, url_removed, page_missing
    summary: str
    url: str = ""
    detail: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def text_change_ratio(old: str, new: str) -> float:
    """0.0 = identical, 1.0 = nothing in common. Word-level, so reflowed
    markup and whitespace never count as a change."""
    if old == new:
        return 0.0
    if not old or not new:
        return 1.0
    ratio = difflib.SequenceMatcher(None, old.split(), new.split()).ratio()
    return round(1.0 - ratio, 4)


def _diff_page(url: str, old: dict, new: dict, keywords: list[str]) -> list[Change]:
    changes: list[Change] = []

    old_prices, new_prices = set(old.get("prices", [])), set(new.get("prices", []))
    if old_prices != new_prices:
        parts = []
        if new_prices - old_prices:
            parts.append("now: " + ", ".join(sorted(new_prices - old_prices)))
        if old_prices - new_prices:
            parts.append("gone: " + ", ".join(sorted(old_prices - new_prices)))
        changes.append(Change("high", "price", "Price-like tokens changed", url, "; ".join(parts)))

    old_text, new_text = old.get("text", ""), new.get("text", "")
    for kw in keywords:
        was, is_now = kw.lower() in old_text.lower(), kw.lower() in new_text.lower()
        if is_now and not was:
            changes.append(Change("high", "keyword", f'Keyword appeared: "{kw}"', url))
        elif was and not is_now:
            changes.append(Change("medium", "keyword", f'Keyword disappeared: "{kw}"', url))

    if old.get("title", "") != new.get("title", ""):
        changes.append(Change("medium", "title", "Title changed", url,
                              f'"{old.get("title","")}" -> "{new.get("title","")}"'))
    if old.get("meta_description", "") != new.get("meta_description", ""):
        changes.append(Change("medium", "meta", "Meta description changed", url,
                              f'"{old.get("meta_description","")}" -> "{new.get("meta_description","")}"'))
    for tag in ("h1", "h2"):
        if old.get(tag, []) != new.get(tag, []):
            changes.append(Change(
                "medium" if tag == "h1" else "low", "heading", f"{tag.upper()} headings changed", url,
                f"{old.get(tag, [])} -> {new.get(tag, [])}"))

    ratio = text_change_ratio(old_text, new_text)
    if ratio > 0:
        severity = "medium" if ratio >= 0.25 else "low"
        changes.append(Change(severity, "text",
                              f"Visible text changed ({ratio:.0%} of words differ)", url))
    return changes


def diff_rival(old: dict, new: dict) -> list[Change]:
    changes: list[Change] = []
    keywords = new.get("keywords") or old.get("keywords") or []

    old_pages, new_pages = old.get("pages", {}), new.get("pages", {})
    for url in sorted(new_pages):
        if url in old_pages:
            changes.extend(_diff_page(url, old_pages[url], new_pages[url], keywords))
        else:
            changes.append(Change("low", "page_new", "Watched page captured for the first time", url))
    for url in sorted(set(old_pages) - set(new_pages)):
        reason = next((s["reason"] for s in new.get("skips", []) if s["url"] == url), "not fetched this run")
        changes.append(Change("medium", "page_missing", f"Watched page missing this run ({reason})", url))

    old_ids = {i["id"] for i in old.get("feed_items", [])}
    for item in new.get("feed_items", []):
        if item["id"] not in old_ids:
            changes.append(Change("medium", "feed", f'New feed item: "{item["title"]}"',
                                  item.get("link", ""), item.get("published", "")))

    old_urls, new_urls = set(old.get("urls", [])), set(new.get("urls", []))
    for url in sorted(new_urls - old_urls):
        changes.append(Change("low", "url_new", "New URL in sitemap", url))
    for url in sorted(old_urls - new_urls):
        changes.append(Change("low", "url_removed", "URL removed from sitemap", url))

    return sorted(changes, key=lambda c: (SEVERITY_ORDER[c.severity],
                                          KIND_ORDER.get(c.kind, 99), c.url, c.summary))


def diff_runs(old: dict[str, dict], new: dict[str, dict]) -> dict[str, list[Change]]:
    """Diff every rival present in either run."""
    result: dict[str, list[Change]] = {}
    for rival in sorted(set(old) | set(new)):
        if rival not in old:
            result[rival] = [Change("low", "rival_new", "Rival added since the previous snapshot")]
        elif rival not in new:
            result[rival] = [Change("low", "rival_removed", "Rival not in the latest snapshot")]
        else:
            result[rival] = diff_rival(old[rival], new[rival])
    return result
