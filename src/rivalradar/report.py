"""Render a diff as a Markdown digest or JSON."""

from __future__ import annotations

import json

from .diff import Change

_LABEL = {"high": "Worth a look now", "medium": "Changed", "low": "Housekeeping"}


def render_markdown(changes_by_rival: dict[str, list[Change]],
                    from_label: str, to_label: str,
                    skips_by_rival: dict[str, list[dict]] | None = None,
                    briefing: str | None = None) -> str:
    lines = [f"# rivalradar diff — {from_label} → {to_label}", ""]
    if briefing:
        lines += ["## What changed and why it might matter", "",
                  briefing.strip(), "",
                  "_AI briefing from the model you configured, based only on "
                  "the diff below. The diff is the record; verify anything "
                  "you plan to act on._", ""]
    total = sum(len(c) for c in changes_by_rival.values())
    if total == 0:
        lines.append("No changes detected. Quiet week on the radar.")
        lines.append("")
    for rival, changes in changes_by_rival.items():
        lines.append(f"## {rival} — {len(changes)} change(s)")
        lines.append("")
        if not changes:
            lines += ["Nothing changed.", ""]
        current = None
        for change in changes:
            if change.severity != current:
                if current is not None:
                    lines.append("")
                current = change.severity
                lines += [f"### {_LABEL[current]}", ""]
            line = f"- **{change.summary}**"
            if change.url:
                line += f" — {change.url}"
            lines.append(line)
            if change.detail:
                lines.append(f"  - {change.detail}")
        if changes:
            lines.append("")
        skips = (skips_by_rival or {}).get(rival, [])
        if skips:
            lines += ["Skipped this run (politeness / errors):", ""]
            lines += [f"- {s['url']} — {s['reason']}" for s in skips]
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_json(changes_by_rival: dict[str, list[Change]],
                from_label: str, to_label: str,
                skips_by_rival: dict[str, list[dict]] | None = None,
                briefing: str | None = None) -> str:
    data = {
        "from": from_label,
        "to": to_label,
        "rivals": {
            rival: {
                "changes": [c.to_dict() for c in changes],
                "skips": (skips_by_rival or {}).get(rival, []),
            }
            for rival, changes in changes_by_rival.items()
        },
    }
    if briefing:
        data["briefing"] = briefing
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"
