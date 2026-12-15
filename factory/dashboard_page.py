"""Render the dashboard as one HTML page and the JSON of its values.

The page is self-contained: inline CSS, inline SVG, no JavaScript, no external
assets. GitHub text is escaped. The JSON is `json.dumps` with sorted keys.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

from factory.dashboard_load import DashboardError

_CSS = """
body { margin: 0; background: #f4f1ea; color: #1c1915; font-family: sans-serif; line-height: 1.45; }
main { max-width: 1080px; margin: 0 auto; padding: 24px 20px 48px; }
.worst { margin: 0 0 12px; padding: 14px 16px; background: #fff; border-left: 8px solid #9b2226; font-size: 1.35rem; }
.meta, .rule, .points, .note, footer li { color: #3d3832; }
h1 { font-size: 1.1rem; font-weight: 600; margin: 0 0 16px; }
h2 { font-size: 1.05rem; margin: 28px 0 4px; }
table { border-collapse: collapse; background: #fff; margin: 8px 0 4px; }
th, td { border: 1px solid #ddd4c6; padding: 4px 8px; text-align: right; vertical-align: top; }
th:first-child, td:first-child { text-align: left; }
th { background: #efeae1; font-weight: 600; }
.wrap { overflow-x: auto; }
ul { margin: 8px 0; padding-left: 1.2rem; }
footer { margin-top: 28px; font-size: 0.92rem; }
svg text { font-size: 10px; fill: #3d3832; }
"""


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _bars(row: dict[str, Any]) -> str:
    percents = []
    for cell in row["weeks"]:
        match = re.search(r"\((\d+)%\)$", str(cell["value"]))
        percents.append(int(match.group(1)) if match else None)
    if not any(item is not None for item in percents):
        return ""
    width = 56
    height = 96
    parts = [
        (
            f'<svg viewBox="0 0 {width * len(percents)} {height}" '
            f'width="{width * len(percents)}" height="{height}" role="img" '
            f'aria-label="{_esc(row["label"])}">'
        )
    ]
    for index, pct in enumerate(percents):
        label = str(row["weeks"][index]["iso_week"])[-3:]
        x = index * width
        if pct is None:
            parts.append(f'<text x="{x}" y="92">{_esc(label)}</text>')
            continue
        bar = round(pct / 100 * 58)
        parts.append(
            f'<rect x="{x}" y="{64 - bar}" width="28" height="{bar}" fill="#3d5a80"/>'
        )
        parts.append(f'<text x="{x}" y="92">{_esc(label)}</text>')
        percent_y = 60 - bar
        if percent_y < 14:
            parts.append(f'<text x="{x + 1}" y="18" fill="#ffffff">{pct}%</text>')
        else:
            parts.append(f'<text x="{x}" y="{percent_y}">{pct}%</text>')
    parts.append("</svg>")
    return "".join(parts)


def _table(metric: dict[str, Any]) -> str:
    rows = metric["rows"]
    if not rows:
        return ""
    weeks = [cell["iso_week"] for cell in rows[0]["weeks"]]
    head = "".join(f"<th>{_esc(week)}</th>" for week in ["", "all-time", *weeks])
    body = []
    for row in rows:
        cells = "".join(f"<td>{_esc(cell['value'])}</td>" for cell in row["weeks"])
        body.append(
            f"<tr><th>{_esc(row['label'])}</th><td>{_esc(row['all_time'])}</td>{cells}</tr>"
        )
    chart = _bars(rows[0])
    return f'<div class="wrap"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>{chart}'


def _stuck_list(report: dict[str, Any]) -> str:
    if not report["stuck"]:
        return "<p>No open issue or PR is sitting in one factory stage past the threshold.</p>"
    items = []
    for item in report["stuck"]:
        if item["kind"] == "pr":
            who = f"PR #{item['number']} (issue #{item['issue']})"
        else:
            who = f"issue #{item['number']}"
        items.append(
            f"<li>{_esc(who)} {_esc(item['label'])} {_esc(item['age_days'])} days</li>"
        )
    return f'<ul id="stuck">{"".join(items)}</ul>'


def render_html(report: dict[str, Any]) -> str:
    """One self-contained page. Every value comes from `report`; GitHub text is escaped."""
    sections = []
    for metric in report["metrics"]:
        extra = ""
        if metric["id"] == "cycle":
            extra = f'<p class="note">{_esc(metric["queue_wait_line"])}</p>'
        if metric["id"] == "outcomes":
            note = (
                metric.get("note") or "The bad-outcome sample is large enough to share."
            )
            extra = (
                f'<p class="note">{_esc(note)}</p>'
                f"<h3>Stuck now, longer than {int(report['stuck_days'])} days</h3>"
                f"{_stuck_list(report)}"
            )
        sections.append(
            f'<section id="{_esc(metric["id"])}">'
            f"<h2>{_esc(metric['name'])}</h2>"
            f'<p class="points">Points at: {_esc(metric["points_at"])}</p>'
            f"{_table(metric)}{extra}</section>"
        )
    signal_section = (
        '<section id="signals"><h2>Signals</h2>'
        f'<p class="points">{_esc(report["signals"]["points_at"])}</p>'
        f"{_table(report['signals'])}</section>"
    )
    limits = "".join(f"<li>{_esc(item)}</li>" for item in report["limitations"])
    body = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        "<title>Factory dashboard</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
        "<main>",
        f'<p class="worst">{_esc(report["worst"]["line"])}</p>',
        (
            f'<p class="meta">As of {_esc(report["as_of"])} '
            f"({_esc(report['iso_week'])}). "
            "All-time includes this week. The baseline in the line above does not. "
            f"Stuck means longer than {int(report['stuck_days'])} days.</p>"
        ),
        "<h1>Factory dashboard</h1>",
        *sections,
        signal_section,
        "<footer>",
        "<h2>How the worst stage is chosen</h2>",
        f'<p class="rule">{_esc(report["rule"])}</p>',
        "<h2>Limits of this page</h2>",
        f"<ul>{limits}</ul>",
        "<p>Read-only. Standard library and gh. No model call. Nothing was posted.</p>",
        "</footer>",
        "</main>",
        "</body>",
        "</html>",
        "",
    ]
    return "\n".join(body)


def write_report(out: Path, report: dict[str, Any]) -> Path:
    if out.suffix.lower() == ".json":
        raise DashboardError("--out is the HTML file; the JSON is written beside it")
    page = render_html(report)
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    out.write_text(page, encoding="utf-8", newline="\n")
    json_path = out.with_suffix(".json")
    json_path.write_text(payload, encoding="utf-8", newline="\n")
    return json_path
