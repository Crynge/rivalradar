"""Polite HTTP fetching.

Rules baked in, not options:

* ``robots.txt`` is checked before every URL (cached per origin for the run).
  A disallowed URL is skipped with a clear reason. There is no flag to bypass
  it, and a ``Crawl-delay`` in robots.txt raises — never lowers — our delay.
* Requests to the same host are spaced by ``rate_limit_seconds``.
* Conditional requests: stored ``ETag`` / ``Last-Modified`` are sent back, and
  a ``304`` reuses the cached body instead of re-downloading.
* We send one honest, identifying User-Agent. No browser impersonation, no
  cookies, no paywall or login bypass, no social/ad-library scraping.
* A ``429`` or ``503`` stops further requests to that host for the run.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser


@dataclass
class FetchResult:
    url: str
    ok: bool
    body: str = ""
    status: int | None = None
    skip_reason: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    not_modified: bool = False


class _PoliteRedirectHandler(urllib.request.HTTPRedirectHandler):
    """A redirect is a new URL, so it gets its own robots.txt check."""

    def __init__(self, fetcher: "Fetcher"):
        self._fetcher = fetcher

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        ok, reason, _ = self._fetcher.allowed(newurl)
        if not ok:
            self._fetcher._redirect_block = f"redirect to {newurl} {reason}"
            return None  # urllib turns this into an HTTPError for the 3xx
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Fetcher:
    def __init__(self, user_agent: str, rate_limit_seconds: float = 2.0,
                 timeout_seconds: float = 15.0, cache=None, sleep=time.sleep,
                 clock=time.monotonic):
        self.user_agent = user_agent
        self.rate_limit = rate_limit_seconds
        self.timeout = timeout_seconds
        self.cache = cache  # object with get(url)->dict|None, put(url, etag, last_modified, body)
        self._sleep = sleep
        self._clock = clock
        self._robots: dict[str, RobotFileParser | None] = {}
        self._last_request: dict[str, float] = {}
        self._stopped_hosts: dict[str, str] = {}
        self._redirect_block: str | None = None

    # -- robots ---------------------------------------------------------
    def _robots_for(self, origin: str) -> RobotFileParser | None:
        if origin in self._robots:
            return self._robots[origin]
        parser = RobotFileParser()
        robots_url = origin + "/robots.txt"
        parser.set_url(robots_url)
        try:
            req = urllib.request.Request(robots_url, headers={"User-Agent": self.user_agent})
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                text = resp.read().decode("utf-8", errors="replace")
            parser.parse(text.splitlines())
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                parser.parse(["User-agent: *", "Disallow: /"])  # locked door = stay out
            else:  # 404 etc: no robots.txt, standard interpretation is "allowed"
                parser.parse([])
        except (urllib.error.URLError, TimeoutError, OSError):
            self._robots[origin] = None  # unreachable; caller will fail on the real URL too
            return None
        self._robots[origin] = parser
        return parser

    def allowed(self, url: str) -> tuple[bool, str | None, float]:
        """Return (allowed, reason_if_not, effective_delay_seconds)."""
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        parser = self._robots_for(origin)
        if parser is None:
            return True, None, self.rate_limit
        delay = self.rate_limit
        crawl_delay = parser.crawl_delay(self.user_agent)
        if crawl_delay is not None:
            delay = max(delay, float(crawl_delay))
        if not parser.can_fetch(self.user_agent, url):
            return False, f"disallowed by {origin}/robots.txt", delay
        return True, None, delay

    # -- fetching -------------------------------------------------------
    def _wait_turn(self, host: str, delay: float) -> None:
        last = self._last_request.get(host)
        now = self._clock()
        if last is not None and delay > 0:
            remaining = delay - (now - last)
            if remaining > 0:
                self._sleep(remaining)
        self._last_request[host] = self._clock()

    def fetch(self, url: str) -> FetchResult:
        host = urlparse(url).netloc
        if host in self._stopped_hosts:
            return FetchResult(url, ok=False,
                               skip_reason=f"host asked us to slow down earlier ({self._stopped_hosts[host]}); skipping for this run")
        ok, reason, delay = self.allowed(url)
        if not ok:
            return FetchResult(url, ok=False, skip_reason=reason)

        headers = {"User-Agent": self.user_agent, "Accept": "text/html,application/xml,application/rss+xml,application/atom+xml,*/*;q=0.5"}
        cached = self.cache.get(url) if self.cache else None
        if cached:
            if cached.get("etag"):
                headers["If-None-Match"] = cached["etag"]
            if cached.get("last_modified"):
                headers["If-Modified-Since"] = cached["last_modified"]

        self._wait_turn(host, delay)
        self._redirect_block = None
        req = urllib.request.Request(url, headers=headers)
        opener = urllib.request.build_opener(_PoliteRedirectHandler(self))
        try:
            with opener.open(req, timeout=self.timeout) as resp:
                raw = resp.read()
                charset = resp.headers.get_content_charset() or "utf-8"
                body = raw.decode(charset, errors="replace")
                etag, last_mod = resp.headers.get("ETag"), resp.headers.get("Last-Modified")
                if self.cache and (etag or last_mod):
                    self.cache.put(url, etag, last_mod, body)
                return FetchResult(url, ok=True, body=body, status=resp.status,
                                   etag=etag, last_modified=last_mod)
        except urllib.error.HTTPError as exc:
            if self._redirect_block:
                return FetchResult(url, ok=False, status=exc.code,
                                   skip_reason=self._redirect_block)
            if exc.code == 304 and cached:
                return FetchResult(url, ok=True, body=cached["body"], status=304,
                                   etag=cached.get("etag"), last_modified=cached.get("last_modified"),
                                   not_modified=True)
            if exc.code in (429, 503):
                retry = exc.headers.get("Retry-After") if exc.headers else None
                note = f"HTTP {exc.code}" + (f", Retry-After: {retry}" if retry else "")
                self._stopped_hosts[host] = note
                return FetchResult(url, ok=False, status=exc.code,
                                   skip_reason=f"{note} — backing off this host for the rest of the run")
            if exc.code in (401, 403):
                return FetchResult(url, ok=False, status=exc.code,
                                   skip_reason=f"HTTP {exc.code} — behind a login or blocked; rivalradar does not bypass access controls")
            return FetchResult(url, ok=False, status=exc.code, skip_reason=f"HTTP {exc.code}")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return FetchResult(url, ok=False, skip_reason=f"network error: {exc}")
