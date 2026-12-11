"""Parsers for sitemaps, RSS/Atom feeds and HTML page snapshots. Stdlib only."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


# ---------------------------------------------------------------- sitemaps
@dataclass
class SitemapResult:
    urls: list[str] = field(default_factory=list)          # page URLs
    child_sitemaps: list[str] = field(default_factory=list)  # if this was an index
    is_index: bool = False


def parse_sitemap(xml_text: str) -> SitemapResult:
    """Parse a sitemap or sitemap index. Namespaces are ignored on purpose —
    real-world sitemaps use several, and the element names are unambiguous."""
    root = ET.fromstring(xml_text)
    result = SitemapResult(is_index=_local(root.tag) == "sitemapindex")
    for entry in root:
        kind = _local(entry.tag)
        loc = next((c.text.strip() for c in entry if _local(c.tag) == "loc" and c.text), None)
        if not loc:
            continue
        if kind == "sitemap":
            result.child_sitemaps.append(loc)
        elif kind == "url":
            result.urls.append(loc)
    return result


# ------------------------------------------------------------------- feeds
@dataclass
class FeedItem:
    id: str
    title: str
    link: str
    published: str = ""


def parse_feed(xml_text: str) -> list[FeedItem]:
    """Parse RSS 2.0 or Atom into a flat list of items."""
    root = ET.fromstring(xml_text)
    items: list[FeedItem] = []
    for node in root.iter():
        if _local(node.tag) not in ("item", "entry"):
            continue
        fields: dict[str, str] = {}
        link = ""
        for child in node:
            name = _local(child.tag)
            if name == "link":
                # RSS: text content. Atom: href attribute, prefer rel=alternate.
                href = child.get("href")
                if href and child.get("rel", "alternate") == "alternate":
                    link = href
                elif child.text and child.text.strip():
                    link = child.text.strip()
            elif child.text:
                fields.setdefault(name, child.text.strip())
        title = fields.get("title", "(untitled)")
        item_id = fields.get("guid") or fields.get("id") or link or title
        published = fields.get("pubdate") or fields.get("published") or fields.get("updated") or fields.get("date", "")
        items.append(FeedItem(id=item_id, title=title, link=link, published=published))
    return items


# -------------------------------------------------------------------- HTML
# Price-like tokens: $49, $49.00, €1,299, £9/mo, ₹4,999, 49 USD, USD 49
_PRICE_RE = re.compile(
    r"(?:[$€£₹¥]\s?\d[\d,]*(?:\.\d{1,2})?(?:\s?/\s?(?:mo|month|yr|year|user|seat))?"
    r"|\b(?:USD|EUR|GBP|INR|AUD|CAD)\s?\d[\d,]*(?:\.\d{1,2})?"
    r"|\b\d[\d,]*(?:\.\d{1,2})?\s?(?:USD|EUR|GBP|INR|AUD|CAD)\b)"
)
_SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "iframe"}


def normalise_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def extract_prices(text: str) -> list[str]:
    """Unique price-like tokens, in first-seen order, whitespace-normalised."""
    seen: dict[str, None] = {}
    for match in _PRICE_RE.findall(text):
        seen.setdefault(normalise_text(match).replace(" /", "/").replace("/ ", "/"), None)
    return list(seen)


@dataclass
class PageSnapshot:
    url: str
    title: str = ""
    meta_description: str = ""
    h1: list[str] = field(default_factory=list)
    h2: list[str] = field(default_factory=list)
    text: str = ""
    prices: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.meta_description = ""
        self.headings: dict[str, list[str]] = {"h1": [], "h2": []}
        self.text_parts: list[str] = []
        self._stack: list[str] = []
        self._heading_buffer: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        self._stack.append(tag)
        if tag == "meta":
            a = {k.lower(): (v or "") for k, v in attrs}
            if a.get("name", "").lower() == "description" and a.get("content"):
                self.meta_description = normalise_text(a["content"])
        if tag in ("h1", "h2"):
            self._heading_buffer = []

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("h1", "h2") and self._heading_buffer is not None:
            text = normalise_text(" ".join(self._heading_buffer))
            if text:
                self.headings[tag].append(text)
            self._heading_buffer = None
        # Pop up to the matching open tag; tolerate sloppy HTML.
        if tag in self._stack:
            while self._stack and self._stack.pop() != tag:
                pass

    def handle_data(self, data):
        if not data.strip() or _SKIP_TAGS & set(self._stack):
            return
        if "title" in self._stack:
            self.title_parts.append(data)
            return
        if self._heading_buffer is not None:
            self._heading_buffer.append(data)
        if "head" not in self._stack:
            self.text_parts.append(data)


def parse_page(url: str, html: str) -> PageSnapshot:
    parser = _PageParser()
    parser.feed(html)
    parser.close()
    text = normalise_text(" ".join(parser.text_parts))
    return PageSnapshot(
        url=url,
        title=normalise_text(" ".join(parser.title_parts)),
        meta_description=parser.meta_description,
        h1=parser.headings["h1"],
        h2=parser.headings["h2"],
        text=text,
        prices=extract_prices(text),
    )
