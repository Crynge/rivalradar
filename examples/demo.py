#!/usr/bin/env python3
"""Offline demo: no internet, no real competitor, real diff.

Serves examples/fixture-site/v1 on localhost, takes a snapshot, swaps the
site to v2 (prices up, positioning changed, new pages, a changelog post),
takes a second snapshot, and prints the diff report.

    python3 examples/demo.py
"""

from __future__ import annotations

import mimetypes
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from rivalradar.cli import main  # noqa: E402

STATE = {"root": ROOT / "examples" / "fixture-site" / "v1"}


class FixtureHandler(BaseHTTPRequestHandler):
    # Deliberately sends no ETag/Last-Modified: v1 and v2 files may share an
    # mtime second, and a spurious 304 would hide the very changes we demo.
    def do_GET(self):  # noqa: N802 (http.server API)
        rel = unquote(urlparse(self.path).path).lstrip("/") or "index.html"
        target = (STATE["root"] / rel).resolve()
        if not str(target).startswith(str(STATE["root"].resolve())) or not target.is_file():
            self.send_error(404)
            return
        body = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(target.name)[0] or "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # keep the demo output readable
        pass


def run_demo() -> int:
    try:
        server = ThreadingHTTPServer(("127.0.0.1", 8765), FixtureHandler)
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "rivalradar.toml"
            db = Path(tmp) / "demo.db"
            config.write_text(f'''
user_agent = "rivalradar/0.1 (offline demo; +https://github.com/Crynge/rivalradar)"
rate_limit_seconds = 0.0
timeout_seconds = 5

[[rivals]]
name = "Acme (fixture)"
sitemaps = ["{base}/sitemap.xml"]
feeds = ["{base}/changelog.xml"]
pages = ["{base}/", "{base}/pricing.html", "{base}/private/beta.html"]
keywords = ["SOC 2", "free trial", "enterprise"]
''', encoding="utf-8")
            common = ["--config", str(config), "--db", str(db)]

            print("=== Snapshot 1: fixture site v1 ===")
            main(["snapshot", *common])
            STATE["root"] = ROOT / "examples" / "fixture-site" / "v2"
            print("\n=== Snapshot 2: the site changed (v2) ===")
            main(["snapshot", *common])
            print("\n=== Diff ===\n")
            return main(["diff", *common])
    finally:
        server.shutdown()


if __name__ == "__main__":
    raise SystemExit(run_demo())
