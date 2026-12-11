"""TOML configuration loading and validation.

Example::

    user_agent = "rivalradar/0.1 (+https://example.com/about-this-bot; contact: you@example.com)"
    rate_limit_seconds = 2.0
    timeout_seconds = 15

    [[rivals]]
    name = "Acme"
    sitemaps = ["https://acme.example/sitemap.xml"]
    feeds = ["https://acme.example/blog/feed.xml"]
    pages = ["https://acme.example/pricing"]
    keywords = ["free trial", "enterprise"]
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_USER_AGENT = (
    "rivalradar/0.1 (polite competitor monitor; respects robots.txt; "
    "set user_agent in your config to identify yourself with a contact URL)"
)


class ConfigError(ValueError):
    pass


@dataclass
class Rival:
    name: str
    sitemaps: list[str] = field(default_factory=list)
    feeds: list[str] = field(default_factory=list)
    pages: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)


@dataclass
class Config:
    rivals: list[Rival]
    user_agent: str = DEFAULT_USER_AGENT
    rate_limit_seconds: float = 2.0
    timeout_seconds: float = 15.0
    max_sitemaps_per_rival: int = 20


def _check_url(url: str, where: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ConfigError(f"{where}: not an http(s) URL: {url!r}")
    return url


def _str_list(value: object, where: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return list(value)
    raise ConfigError(f"{where}: expected a string or list of strings")


def load_config(path: str | Path) -> Config:
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"config file not found: {path} (run `rivalradar init` first)")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: invalid TOML: {exc}") from exc

    raw_rivals = data.get("rivals")
    if not isinstance(raw_rivals, list) or not raw_rivals:
        raise ConfigError(f"{path}: at least one [[rivals]] table is required")

    rivals: list[Rival] = []
    seen: set[str] = set()
    for i, raw in enumerate(raw_rivals):
        if not isinstance(raw, dict):
            raise ConfigError(f"rivals[{i}]: expected a table")
        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ConfigError(f"rivals[{i}]: 'name' is required")
        if name in seen:
            raise ConfigError(f"duplicate rival name: {name!r}")
        seen.add(name)
        rival = Rival(
            name=name,
            sitemaps=[_check_url(u, f"{name}.sitemaps") for u in _str_list(raw.get("sitemaps"), f"{name}.sitemaps")],
            feeds=[_check_url(u, f"{name}.feeds") for u in _str_list(raw.get("feeds"), f"{name}.feeds")],
            pages=[_check_url(u, f"{name}.pages") for u in _str_list(raw.get("pages"), f"{name}.pages")],
            keywords=_str_list(raw.get("keywords"), f"{name}.keywords"),
        )
        if not (rival.sitemaps or rival.feeds or rival.pages):
            raise ConfigError(f"{name}: give at least one of sitemaps, feeds or pages")
        rivals.append(rival)

    rate = float(data.get("rate_limit_seconds", 2.0))
    timeout = float(data.get("timeout_seconds", 15.0))
    if rate < 0:
        raise ConfigError("rate_limit_seconds must be >= 0")
    if timeout <= 0:
        raise ConfigError("timeout_seconds must be > 0")
    user_agent = data.get("user_agent", DEFAULT_USER_AGENT)
    if not isinstance(user_agent, str) or not user_agent.strip():
        raise ConfigError("user_agent must be a non-empty string — identify yourself honestly")
    return Config(
        rivals=rivals,
        user_agent=user_agent,
        rate_limit_seconds=rate,
        timeout_seconds=timeout,
        max_sitemaps_per_rival=int(data.get("max_sitemaps_per_rival", 20)),
    )


SAMPLE_CONFIG = '''# rivalradar configuration
# Docs: https://github.com/Crynge/rivalradar#configuration-reference
#
# Politeness defaults: robots.txt is always respected (there is no switch to
# turn it off), requests to the same host are spaced out, and unchanged
# resources are revalidated with ETag / Last-Modified instead of re-downloaded.

# Identify yourself honestly. Put a real page or email a site owner can use
# to reach you. Do not pretend to be a browser.
user_agent = "rivalradar/0.1 (+https://your-site.example/about; contact: you@your-site.example)"

# Minimum seconds between two requests to the same host.
rate_limit_seconds = 2.0
timeout_seconds = 15

# Cap on child sitemaps fetched from a sitemap index, per rival.
max_sitemaps_per_rival = 20

[[rivals]]
name = "Acme"
sitemaps = ["https://acme.example/sitemap.xml"]
feeds = ["https://acme.example/blog/feed.xml"]
pages = ["https://acme.example/", "https://acme.example/pricing"]
keywords = ["free trial", "enterprise", "soc 2"]

# [[rivals]]
# name = "Globex"
# sitemaps = ["https://globex.example/sitemap_index.xml"]
# pages = ["https://globex.example/pricing"]
'''
