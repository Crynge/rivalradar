"""argparse CLI: init / snapshot / diff (alias: report) / history."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .config import SAMPLE_CONFIG, ConfigError, load_config
from .diff import diff_runs
from .fetch import Fetcher
from .llm import LLMError, LLMSettings, explain_digest
from .report import render_json, render_markdown
from .snapshot import snapshot_all
from .store import Store


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", default="rivalradar.toml", help="config file (default: rivalradar.toml)")
    p.add_argument("--db", default=".rivalradar.db", help="SQLite database (default: .rivalradar.db)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rivalradar",
        description="Watch competitors the polite way: sitemaps, RSS/changelogs and "
                    "robots-respecting page snapshots, diffed into a readable report.",
    )
    parser.add_argument("--version", action="version", version=f"rivalradar {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="write a sample rivalradar.toml")
    p.add_argument("--config", default="rivalradar.toml")
    p.add_argument("--force", action="store_true", help="overwrite an existing config")

    p = sub.add_parser("snapshot", help="fetch every rival once and store a snapshot")
    _add_common(p)

    for name in ("diff", "report"):
        p = sub.add_parser(name, help="diff two snapshot runs (default: the latest two)")
        _add_common(p)
        p.add_argument("--from", dest="from_run", type=int, help="older run id")
        p.add_argument("--to", dest="to_run", type=int, help="newer run id")
        p.add_argument("--format", choices=("md", "json"), default="md")
        p.add_argument("--out", help="write the report to this file instead of stdout")
        p.add_argument("--exit-code", action="store_true",
                       help="exit 1 if anything changed (handy in cron/CI)")
        p.add_argument("--explain", "--summarise", "--summarize", dest="explain",
                       action="store_true",
                       help="add an AI 'what changed and why it might matter' briefing, "
                            "using a model you configure yourself "
                            "(RIVALRADAR_LLM_API_KEY / _BASE_URL / _MODEL; local Ollama "
                            "works). Optional: without it, or with nothing configured, "
                            "you get the full diff exactly as before")

    p = sub.add_parser("history", help="list snapshot runs")
    _add_common(p)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init":
            path = Path(args.config)
            if path.exists() and not args.force:
                print(f"{path} already exists (use --force to overwrite)", file=sys.stderr)
                return 2
            path.write_text(SAMPLE_CONFIG, encoding="utf-8")
            print(f"Wrote {path}. Edit the rivals and the user_agent, then run: rivalradar snapshot")
            return 0

        if args.command == "snapshot":
            config = load_config(args.config)
            with Store(args.db) as store:
                fetcher = Fetcher(config.user_agent, config.rate_limit_seconds,
                                  config.timeout_seconds, cache=store)
                payloads = snapshot_all(config, fetcher)
                run_id = store.add_run(payloads)
            for name, payload in payloads.items():
                print(f"{name}: {len(payload['urls'])} sitemap URLs, "
                      f"{len(payload['feed_items'])} feed items, "
                      f"{len(payload['pages'])} pages, {len(payload['skips'])} skipped")
                for skip in payload["skips"]:
                    print(f"  skipped {skip['url']} — {skip['reason']}")
            print(f"Stored snapshot run {run_id} in {args.db}")
            return 0

        if args.command in ("diff", "report"):
            with Store(args.db) as store:
                if args.from_run and args.to_run:
                    from_id, to_id = args.from_run, args.to_run
                elif args.from_run or args.to_run:
                    print("--from and --to must be given together", file=sys.stderr)
                    return 2
                else:
                    from_id, to_id = store.latest_two()
                old, new = store.get_run(from_id), store.get_run(to_id)
                from_label = f"run {from_id} ({store.run_time(from_id)})"
                to_label = f"run {to_id} ({store.run_time(to_id)})"
            changes = diff_runs(old, new)
            skips = {r: p.get("skips", []) for r, p in new.items()}
            briefing = None
            if args.explain:
                # Opt-in and strictly additive: no model configured, no
                # changes, or a model error all leave the full diff (and
                # the exit code) exactly as they would have been.
                settings = LLMSettings.from_env()
                if not any(changes.values()):
                    print("No changes detected, so no AI briefing was requested.",
                          file=sys.stderr)
                elif not settings.configured:
                    print("Skipping the AI briefing: no model configured "
                          "(set RIVALRADAR_LLM_API_KEY, or RIVALRADAR_LLM_BASE_URL "
                          "for a local Ollama). The full diff is unaffected.",
                          file=sys.stderr)
                else:
                    digest = render_markdown(changes, from_label, to_label, skips)
                    try:
                        briefing = explain_digest(digest, settings)
                    except LLMError as exc:
                        print(f"AI briefing unavailable ({exc}); "
                              "showing the full diff without it.", file=sys.stderr)
            render = render_json if args.format == "json" else render_markdown
            text = render(changes, from_label, to_label, skips, briefing=briefing)
            if args.out:
                Path(args.out).write_text(text, encoding="utf-8")
                print(f"Wrote {args.out}")
            else:
                sys.stdout.write(text)
            if args.exit_code and any(changes.values()):
                return 1
            return 0

        if args.command == "history":
            with Store(args.db) as store:
                runs = store.runs()
            if not runs:
                print("No snapshot runs yet. Run: rivalradar snapshot")
                return 0
            for run in runs:
                print(f"run {run['id']:>3}  {run['created_at']}  {run['rivals']} rival(s)")
            return 0
    except (ConfigError, KeyError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
