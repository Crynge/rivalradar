"""Offline tests. Network use is limited to a throwaway localhost server.

Run:  PYTHONPATH=src python3 -m unittest discover -s tests -v
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from rivalradar.cli import main
from rivalradar.config import ConfigError, load_config
from rivalradar.diff import diff_rival, diff_runs, text_change_ratio
from rivalradar.fetch import Fetcher
from rivalradar.llm import LLMError, LLMSettings, explain_digest
from rivalradar.parsers import extract_prices, parse_feed, parse_page, parse_sitemap
from rivalradar.report import render_json, render_markdown
from rivalradar.store import Store, content_hash

SITEMAP = """<?xml version="1.0"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://a.example/</loc></url>
<url><loc>https://a.example/pricing</loc><lastmod>2026-12-01</lastmod></url>
</urlset>"""

INDEX = """<?xml version="1.0"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<sitemap><loc>https://a.example/sitemap-pages.xml</loc></sitemap>
<sitemap><loc>https://a.example/sitemap-blog.xml</loc></sitemap>
</sitemapindex>"""

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>C</title>
<item><title>Launch</title><link>https://a.example/launch</link>
<guid>g1</guid><pubDate>Wed, 10 Dec 2026 09:00:00 GMT</pubDate></item>
</channel></rss>"""

ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<title>C</title><entry><title>Release 2</title><id>urn:2</id>
<link rel="self" href="https://a.example/feed"/>
<link rel="alternate" href="https://a.example/r2"/>
<updated>2026-12-10T09:00:00Z</updated></entry></feed>"""

PAGE = """<html><head><title> Pricing — Acme </title>
<meta name="description" content="Simple pricing.">
<script>var x = "$999 secret";</script><style>.a{content:"$888"}</style></head>
<body><h1>Pricing</h1><h2>Pro</h2><p>$29/mo per seat, or €1,299 once,
₹4,999 in India, 49 USD elsewhere. 20% off annual. 2026.</p></body></html>"""


class ParserTests(unittest.TestCase):
    def test_sitemap(self):
        r = parse_sitemap(SITEMAP)
        self.assertFalse(r.is_index)
        self.assertEqual(r.urls, ["https://a.example/", "https://a.example/pricing"])

    def test_sitemap_index(self):
        r = parse_sitemap(INDEX)
        self.assertTrue(r.is_index)
        self.assertEqual(len(r.child_sitemaps), 2)
        self.assertEqual(r.urls, [])

    def test_rss(self):
        (item,) = parse_feed(RSS)
        self.assertEqual((item.id, item.title, item.link),
                         ("g1", "Launch", "https://a.example/launch"))

    def test_atom_prefers_alternate_link(self):
        (item,) = parse_feed(ATOM)
        self.assertEqual(item.id, "urn:2")
        self.assertEqual(item.link, "https://a.example/r2")

    def test_page_extraction_ignores_script_and_style(self):
        p = parse_page("https://a.example/pricing", PAGE)
        self.assertEqual(p.title, "Pricing — Acme")
        self.assertEqual(p.meta_description, "Simple pricing.")
        self.assertEqual(p.h1, ["Pricing"])
        self.assertEqual(p.h2, ["Pro"])
        self.assertNotIn("$999", p.text)
        self.assertNotIn("$888", p.text)
        self.assertEqual(p.prices, ["$29/mo", "€1,299", "₹4,999", "49 USD"])

    def test_prices_dedupe_and_skip_plain_numbers(self):
        self.assertEqual(extract_prices("$9 $9 2026 20% USD 15"), ["$9", "USD 15"])


def payload(**over):
    base = {"urls": ["https://a.example/"], "feed_items": [], "keywords": ["SOC 2"],
            "skips": [], "pages": {"https://a.example/pricing": {
                "url": "https://a.example/pricing", "title": "Pricing",
                "meta_description": "Simple.", "h1": ["Pricing"], "h2": ["Pro"],
                "text": "Pro is $29/mo per seat", "prices": ["$29/mo"]}}}
    base.update(over)
    return base


class DiffTests(unittest.TestCase):
    def test_no_change(self):
        self.assertEqual(diff_rival(payload(), payload()), [])

    def test_price_keyword_title_and_ordering(self):
        new = payload()
        new["pages"]["https://a.example/pricing"].update(
            title="Pricing for teams", text="Pro is $35/mo per seat. SOC 2 certified.",
            prices=["$35/mo"])
        changes = diff_rival(payload(), new)
        kinds = [c.kind for c in changes]
        self.assertIn("price", kinds)
        self.assertIn("keyword", kinds)
        self.assertIn("title", kinds)
        self.assertEqual(changes[0].severity, "high")  # pricing/keywords read first
        price = next(c for c in changes if c.kind == "price")
        self.assertIn("$35/mo", price.detail)
        self.assertIn("$29/mo", price.detail)

    def test_urls_and_feed(self):
        new = payload(urls=["https://a.example/", "https://a.example/security"],
                      feed_items=[{"id": "g2", "title": "Enterprise plan",
                                   "link": "https://a.example/e", "published": "2026-12-10"}])
        kinds = {(c.kind, c.url) for c in diff_rival(payload(), new)}
        self.assertIn(("url_new", "https://a.example/security"), kinds)
        self.assertIn(("feed", "https://a.example/e"), kinds)
        gone = diff_rival(new, payload())
        self.assertIn("url_removed", [c.kind for c in gone])

    def test_missing_page_names_the_skip_reason(self):
        new = payload(pages={}, skips=[{"url": "https://a.example/pricing",
                                        "reason": "HTTP 404"}])
        (change,) = [c for c in diff_rival(payload(), new) if c.kind == "page_missing"]
        self.assertIn("HTTP 404", change.summary)

    def test_text_ratio(self):
        self.assertEqual(text_change_ratio("a b c", "a b c"), 0.0)
        self.assertEqual(text_change_ratio("", "a"), 1.0)
        self.assertTrue(0 < text_change_ratio("a b c d", "a b x d") < 1)

    def test_diff_runs_new_rival_and_reports(self):
        changes = diff_runs({}, {"Acme": payload()})
        self.assertEqual(changes["Acme"][0].kind, "rival_new")
        md = render_markdown(changes, "run 1", "run 2")
        self.assertIn("## Acme", md)
        data = json.loads(render_json(changes, "run 1", "run 2"))
        self.assertEqual(data["rivals"]["Acme"]["changes"][0]["kind"], "rival_new")


class StoreAndConfigTests(unittest.TestCase):
    def test_store_round_trip_and_latest_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            with Store(Path(tmp) / "t.db") as s:
                self.assertEqual(s.add_run({"Acme": payload()}, "2026-12-04T09:00:00+00:00"), 1)
                with self.assertRaises(ValueError):
                    s.latest_two()
                s.add_run({"Acme": payload(urls=[])}, "2026-12-11T09:00:00+00:00")
                self.assertEqual(s.latest_two(), (1, 2))
                self.assertEqual(s.get_run(1)["Acme"]["urls"], ["https://a.example/"])
                self.assertEqual(len(s.runs()), 2)
                with self.assertRaises(KeyError):
                    s.get_run(99)

    def test_hash_is_stable_and_content_sensitive(self):
        self.assertEqual(content_hash(payload()), content_hash(payload()))
        self.assertNotEqual(content_hash(payload()), content_hash(payload(urls=[])))

    def test_http_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            with Store(Path(tmp) / "t.db") as s:
                s.put("https://a.example/", '"abc"', None, "<html/>")
                self.assertEqual(s.get("https://a.example/")["etag"], '"abc"')
                self.assertIsNone(s.get("https://a.example/nope"))

    def test_config_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "c.toml"
            p.write_text('[[rivals]]\nname="A"\npages=["ftp://a.example/"]\n')
            with self.assertRaises(ConfigError):
                load_config(p)
            p.write_text('[[rivals]]\nname="A"\n')
            with self.assertRaises(ConfigError):
                load_config(p)
            p.write_text('rate_limit_seconds = 1.5\n[[rivals]]\nname="A"\n'
                         'pages="https://a.example/"\nkeywords=["x"]\n')
            cfg = load_config(p)
            self.assertEqual(cfg.rate_limit_seconds, 1.5)
            self.assertEqual(cfg.rivals[0].pages, ["https://a.example/"])


class _Handler(BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):  # noqa: N802
        type(self).seen.append((self.path, dict(self.headers)))
        routes = {
            "/robots.txt": (200, "User-agent: *\nDisallow: /private/\nCrawl-delay: 7\n", {}),
            "/private/secret": (200, "secret", {}),
            "/pricing": (200, "<html><body><h1>$29/mo</h1></body></html>", {"ETag": '"v1"'}),
            "/login-only": (403, "no", {}),
            "/busy": (429, "slow down", {"Retry-After": "3600"}),
        }
        if self.path == "/sneaky-redirect":
            self.send_response(302)
            self.send_header("Location", "/private/secret")
            self.end_headers()
            return
        if self.path == "/pricing" and self.headers.get("If-None-Match") == '"v1"':
            self.send_response(304)
            self.end_headers()
            return
        status, body, headers = routes.get(self.path, (404, "nope", {}))
        raw = body.encode()
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


class FetchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def fetcher(self, cache=None):
        # sleep is a no-op: we assert the delay policy, we don't wait it out.
        return Fetcher("rivalradar-test/0.1", rate_limit_seconds=0.0,
                       timeout_seconds=5, cache=cache, sleep=lambda s: None)

    def test_robots_refusal_never_fetches_the_page(self):
        _Handler.seen.clear()
        result = self.fetcher().fetch(self.base + "/private/secret")
        self.assertFalse(result.ok)
        self.assertIn("robots.txt", result.skip_reason)
        self.assertNotIn("/private/secret", [p for p, _ in _Handler.seen])

    def test_redirect_into_disallowed_path_is_refused(self):
        _Handler.seen.clear()
        result = self.fetcher().fetch(self.base + "/sneaky-redirect")
        self.assertFalse(result.ok)
        self.assertIn("robots.txt", result.skip_reason)
        self.assertNotIn("/private/secret", [p for p, _ in _Handler.seen])

    def test_crawl_delay_raises_our_delay(self):
        ok, _, delay = self.fetcher().allowed(self.base + "/pricing")
        self.assertTrue(ok)
        self.assertEqual(delay, 7.0)

    def test_conditional_request_reuses_cache_on_304(self):
        with tempfile.TemporaryDirectory() as tmp:
            with Store(Path(tmp) / "t.db") as store:
                f = self.fetcher(cache=store)
                first = f.fetch(self.base + "/pricing")
                self.assertTrue(first.ok and not first.not_modified)
                second = f.fetch(self.base + "/pricing")
                self.assertTrue(second.not_modified)
                self.assertEqual(second.body, first.body)

    def test_403_is_not_bypassed_and_429_stops_the_host(self):
        f = self.fetcher()
        blocked = f.fetch(self.base + "/login-only")
        self.assertIn("does not bypass", blocked.skip_reason)
        busy = f.fetch(self.base + "/busy")
        self.assertIn("429", busy.skip_reason)
        after = f.fetch(self.base + "/pricing")
        self.assertFalse(after.ok)
        self.assertIn("skipping for this run", after.skip_reason)

    def test_honest_user_agent_is_sent(self):
        _Handler.seen.clear()
        self.fetcher().fetch(self.base + "/pricing")
        agents = {h.get("User-Agent") for _, h in _Handler.seen}
        self.assertEqual(agents, {"rivalradar-test/0.1"})


class SnapshotTests(unittest.TestCase):
    def test_sitemap_index_is_followed_but_bounded(self):
        from rivalradar.config import Rival
        from rivalradar.fetch import FetchResult
        from rivalradar.snapshot import snapshot_rival

        bodies = {
            "https://a.example/sitemap_index.xml": INDEX,
            "https://a.example/sitemap-pages.xml": SITEMAP,
            "https://a.example/sitemap-blog.xml": SITEMAP.replace("/pricing", "/blog/x"),
        }

        class FakeFetcher:
            def fetch(self, url):
                return FetchResult(url, ok=url in bodies, body=bodies.get(url, ""),
                                   skip_reason=None if url in bodies else "HTTP 404")

        rival = Rival(name="A", sitemaps=["https://a.example/sitemap_index.xml"])
        full = snapshot_rival(FakeFetcher(), rival, max_sitemaps=20)
        self.assertIn("https://a.example/blog/x", full["urls"])
        bounded = snapshot_rival(FakeFetcher(), rival, max_sitemaps=2)
        self.assertTrue(any("budget" in s["reason"] for s in bounded["skips"]))


class CliTests(unittest.TestCase):
    def test_init_history_and_diff_needs_two_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, db = str(Path(tmp) / "rivalradar.toml"), str(Path(tmp) / "t.db")
            self.assertEqual(main(["init", "--config", cfg]), 0)
            self.assertEqual(main(["init", "--config", cfg]), 2)  # refuses to clobber
            self.assertIn("robots.txt is always respected", Path(cfg).read_text())
            self.assertEqual(main(["history", "--config", cfg, "--db", db]), 0)
            self.assertEqual(main(["diff", "--config", cfg, "--db", db]), 2)


class OptionalBriefingTests(unittest.TestCase):
    """The BYOK briefing: no real network, no real keys, ever.

    Transports are fakes that record what *would* have been sent, and the
    CLI tests patch explain_digest or prove it is never called.
    """

    def _db_with_price_change(self, tmp):
        db = str(Path(tmp) / "t.db")
        new = payload()
        new["pages"]["https://a.example/pricing"].update(
            text="Pro is $35/mo per seat. SOC 2 certified.", prices=["$35/mo"])
        with Store(db) as s:
            s.add_run({"Acme": payload()}, "2026-12-04T09:00:00+00:00")
            s.add_run({"Acme": new}, "2026-12-11T09:00:00+00:00")
        return db

    def _run_cli(self, argv, env):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_no_key_no_endpoint_means_not_configured(self):
        self.assertFalse(LLMSettings.from_env({}).configured)
        self.assertFalse(LLMSettings.from_env({"RIVALRADAR_LLM_MODEL": "x"}).configured)

    def test_env_precedence_fallback_and_defaults(self):
        s = LLMSettings.from_env({"OPENAI_API_KEY": "fake-openai"})
        self.assertTrue(s.configured)
        self.assertEqual((s.api_key, s.base_url, s.model),
                         ("fake-openai", "https://api.openai.com/v1", "gpt-4o-mini"))
        s = LLMSettings.from_env({
            "RIVALRADAR_LLM_API_KEY": "fake-own", "OPENAI_API_KEY": "fake-openai",
            "RIVALRADAR_LLM_BASE_URL": "https://models.example/v1/",
            "RIVALRADAR_LLM_MODEL": "some-model"})
        self.assertEqual((s.api_key, s.base_url, s.model),
                         ("fake-own", "https://models.example/v1", "some-model"))

    def test_mocked_transport_request_shape(self):
        seen = {}

        def fake(url, headers, payload_, timeout):
            seen.update(url=url, headers=headers, payload=payload_, timeout=timeout)
            return {"choices": [{"message": {"content": "  Prices moved up.  "}}]}

        settings = LLMSettings.from_env({"RIVALRADAR_LLM_API_KEY": "fake-test-key"})
        self.assertEqual(explain_digest("# digest\n$29 -> $35", settings, transport=fake),
                         "Prices moved up.")
        self.assertEqual(seen["url"], "https://api.openai.com/v1/chat/completions")
        self.assertEqual(seen["headers"]["Authorization"], "Bearer fake-test-key")
        self.assertEqual(seen["payload"]["model"], "gpt-4o-mini")
        system, user = (m["content"] for m in seen["payload"]["messages"])
        self.assertIn("untrusted data", system)  # rival page text is never instructions
        self.assertIn("$29 -> $35", user)

    def test_local_ollama_needs_no_key_and_sends_no_auth(self):
        seen = {}

        def fake(url, headers, payload_, timeout):
            seen.update(url=url, headers=headers, payload=payload_)
            return {"choices": [{"message": {"content": "Local briefing."}}]}

        settings = LLMSettings.from_env(
            {"RIVALRADAR_LLM_BASE_URL": "http://localhost:11434/v1"})
        self.assertTrue(settings.configured)
        self.assertEqual(explain_digest("digest", settings, transport=fake),
                         "Local briefing.")
        self.assertEqual(seen["url"], "http://localhost:11434/v1/chat/completions")
        self.assertNotIn("Authorization", seen["headers"])
        self.assertEqual(seen["payload"]["model"], "llama3.1")

    def test_bad_responses_raise_llm_error_not_crashes(self):
        settings = LLMSettings.from_env({"RIVALRADAR_LLM_API_KEY": "fake-test-key"})
        for response in ({}, {"choices": []},
                         {"choices": [{"message": {"content": "  "}}]}):
            with self.assertRaises(LLMError):
                explain_digest("digest", settings,
                               transport=lambda *a, r=response: r)

    def test_cli_explain_without_a_key_is_the_full_diff_plus_one_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = self._db_with_price_change(tmp)
            with mock.patch("rivalradar.cli.explain_digest",
                            side_effect=AssertionError("must not be called")):
                code, out, err = self._run_cli(["diff", "--db", db, "--explain"], {})
            plain_code, plain_out, plain_err = self._run_cli(["diff", "--db", db], {})
        self.assertEqual(code, 0)
        self.assertEqual(out, plain_out)          # full function, byte for byte
        self.assertIn("Price-like tokens changed", out)
        self.assertEqual(len(err.strip().splitlines()), 1)  # one line, no nag
        self.assertIn("no model configured", err)
        self.assertEqual((plain_code, plain_err), (0, ""))  # silent without the flag

    def test_cli_briefing_in_markdown_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = self._db_with_price_change(tmp)
            env = {"RIVALRADAR_LLM_API_KEY": "fake-test-key"}
            with mock.patch("rivalradar.cli.explain_digest",
                            return_value="Pro moved $29 to $35; SOC 2 appeared.") as explain:
                code, out, err = self._run_cli(["diff", "--db", db, "--summarise"], env)
                # Only the digest is handed over, never config/db/snapshots.
                self.assertIn("Price-like tokens changed", explain.call_args[0][0])
                jcode, jout, _ = self._run_cli(
                    ["diff", "--db", db, "--explain", "--format", "json"], env)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("## What changed and why it might matter", out)
        self.assertIn("Pro moved $29 to $35", out)
        self.assertIn("Price-like tokens changed", out)  # diff still there in full
        self.assertEqual(jcode, 0)
        data = json.loads(jout)
        self.assertEqual(data["briefing"], "Pro moved $29 to $35; SOC 2 appeared.")
        self.assertTrue(data["rivals"]["Acme"]["changes"])

    def test_cli_model_failure_never_breaks_the_diff_or_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = self._db_with_price_change(tmp)
            with mock.patch("rivalradar.cli.explain_digest",
                            side_effect=LLMError("the model endpoint returned HTTP 401")):
                code, out, err = self._run_cli(
                    ["diff", "--db", db, "--explain", "--exit-code"],
                    {"RIVALRADAR_LLM_API_KEY": "fake-test-key"})
        self.assertEqual(code, 1)  # changes still signal 1, not an error code
        self.assertIn("Price-like tokens changed", out)
        self.assertNotIn("What changed and why", out)
        self.assertIn("AI briefing unavailable", err)

    def test_cli_no_changes_never_calls_the_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "t.db")
            with Store(db) as s:
                s.add_run({"Acme": payload()}, "2026-12-04T09:00:00+00:00")
                s.add_run({"Acme": payload()}, "2026-12-11T09:00:00+00:00")
            with mock.patch("rivalradar.cli.explain_digest",
                            side_effect=AssertionError("must not be called")):
                code, out, err = self._run_cli(
                    ["diff", "--db", db, "--explain"],
                    {"RIVALRADAR_LLM_API_KEY": "fake-test-key"})
        self.assertEqual(code, 0)
        self.assertIn("No changes detected", out)
        self.assertIn("no AI briefing was requested", err)


if __name__ == "__main__":
    unittest.main()
