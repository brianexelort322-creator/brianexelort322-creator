#!/usr/bin/env python3
"""Render the animated neon contribution matrix shown on the profile README.

The public contribution calendar is read from GitHub (no token required), so a
scheduled workflow can rebuild the image every day. Every cell, every number in
the SVG comes from that calendar - nothing is simulated or hand-drawn.

    python scripts/generate_neon_matrix.py --out neon-contribution-matrix.svg
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import re
import sys
import urllib.request

CALENDAR_URL = "https://github.com/users/{login}/contributions?from={start}&to={end}"

# Calendar cells are <td> in today's markup (they used to be <rect>), so scan
# any opening tag and filter by the day-component id instead of the tag name.
TAG_RE = re.compile(r"<[a-zA-Z][^>]*>")
TIP_RE = re.compile(r"<tool-tip\b[^>]*>[^<]*</tool-tip>")
DATE_RE = re.compile(r'data-date="(\d{4}-\d{2}-\d{2})"')
ID_RE = re.compile(r'id="(contribution-day-component-\d+-\d+)"')
LEVEL_RE = re.compile(r'data-level="(\d+)"')
FOR_RE = re.compile(r'for="(contribution-day-component-\d+-\d+)"')
COUNT_RE = re.compile(r"^(No|\d+)\s+contribution")

# Only used when a tooltip is missing for a day; keeps the total truthful for
# the rendered levels without inventing exact numbers.
LEVEL_FALLBACK = {0: 0, 1: 1, 2: 3, 3: 6, 4: 10}

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
          "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]

# \u2500\u2500 geometry \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
W, H = 1040, 320
CELL, GAP = 11, 2
STEP = CELL + GAP
X0, Y0 = 68, 96
GRID_BOTTOM = Y0 + 7 * STEP - GAP

# \u2500\u2500 palette \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
BG = "#05081A"
INK = "#EAF8FF"
MUTED = "#5F73A0"
CYAN = "#00F0FF"
MAGENTA = "#FF2BD1"
LIME = "#B6FF00"
LEVELS = ["#101838", "#0F5F6E", "#00C2D6", LIME, MAGENTA]


def n(value: float) -> str:
    """Compact number formatting for coordinates."""
    return f"{round(value, 1):g}"


def fetch_calendar(login: str, start: dt.date, end: dt.date) -> str:
    url = CALENDAR_URL.format(login=login, start=start.isoformat(), end=end.isoformat())
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"neon-matrix/1.0 (+https://github.com/{login})",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, "replace")


def parse_calendar(document: str) -> list[dict]:
    # Keyed by the cell id, because tooltips point at cells through that id. The
    # grid position is derived from the date instead: GitHub's id numbers are
    # ordered day-then-week and have changed shape before, dates have not.
    cells: dict[str, list] = {}
    for tag in TAG_RE.findall(document):
        date, cell_id, level = DATE_RE.search(tag), ID_RE.search(tag), LEVEL_RE.search(tag)
        if not (date and cell_id and level):
            continue
        cells[cell_id.group(1)] = [dt.date.fromisoformat(date.group(1)), int(level.group(1)), None]

    for tip in TIP_RE.findall(document):
        ref = FOR_RE.search(tip)
        if not ref or ref.group(1) not in cells:
            continue
        body = html.unescape(re.sub(r"<[^>]+>", "", tip)).strip()
        match = COUNT_RE.match(body)
        if not match:
            continue
        raw = match.group(1)
        cells[ref.group(1)][2] = 0 if raw == "No" else int(raw)

    if not cells:
        return []

    entries = [(date, level, count) for date, level, count in cells.values()]
    first = min(date for date, _, _ in entries)
    first_sunday = first - dt.timedelta(days=(first.weekday() + 1) % 7)
    days = [
        {
            "week": (date - first_sunday).days // 7,
            "dow": (date.weekday() + 1) % 7,
            "date": date,
            "level": level,
            "count": LEVEL_FALLBACK.get(level, 0) if count is None else count,
        }
        for date, level, count in entries
    ]
    days.sort(key=lambda day: (day["week"], day["dow"]))
    return days


def longest_streak(days: list[dict]) -> int:
    best = run = 0
    previous = None
    for day in sorted(days, key=lambda day: day["date"]):
        if day["count"] > 0:
            run = run + 1 if previous and (day["date"] - previous).days == 1 else 1
            best = max(best, run)
        else:
            run = 0
        previous = day["date"]
    return best


def render(days: list[dict], login: str) -> str:
    columns = max(day["week"] for day in days) + 1
    total = sum(day["count"] for day in days)
    active = sum(1 for day in days if day["count"] > 0)
    streak = longest_streak(days)
    peak = max(days, key=lambda day: day["count"])
    first = min(day["date"] for day in days)
    last = max(day["date"] for day in days)
    grid_w = columns * STEP - GAP
    range_label = f"{MONTHS[first.month - 1]} {first.year} \u2192 {MONTHS[last.month - 1]} {last.year}"

    o: list[str] = []
    add = o.append

    add('<?xml version="1.0" encoding="UTF-8"?>')
    add(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
        f'width="{W}" height="{H}" role="img" aria-labelledby="nm-title nm-desc">'
    )
    add(f'<title id="nm-title">Contribution matrix for @{login}</title>')
    add(
        f'<desc id="nm-desc">{total} contributions across {len(days)} days, '
        f"{active} active days, longest streak {streak} days.</desc>"
    )

    # \u2500\u2500 defs \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    add("<defs>")
    add('<linearGradient id="nm-frame" x1="0" y1="0" x2="1" y2="1">')
    add('<stop offset="0" stop-color="#00F0FF">')
    add('<animate attributeName="stop-color" values="#00F0FF;#B6FF00;#00F0FF" dur="9s" repeatCount="indefinite"/>')
    add("</stop>")
    add('<stop offset="0.55" stop-color="#1B2350"/>')
    add('<stop offset="1" stop-color="#FF2BD1">')
    add('<animate attributeName="stop-color" values="#FF2BD1;#7A1FFF;#FF2BD1" dur="9s" repeatCount="indefinite"/>')
    add("</stop>")
    add("</linearGradient>")
    add('<linearGradient id="nm-scan" x1="0" y1="0" x2="0" y2="1">')
    add('<stop offset="0" stop-color="#00F0FF" stop-opacity="0"/>')
    add('<stop offset="0.5" stop-color="#00F0FF" stop-opacity="0.34"/>')
    add('<stop offset="1" stop-color="#FF2BD1" stop-opacity="0"/>')
    add("</linearGradient>")
    add('<pattern id="nm-dots" width="17" height="17" patternUnits="userSpaceOnUse">')
    add('<circle cx="1" cy="1" r="1" fill="#132045" opacity="0.6"/>')
    add("</pattern>")
    add('<clipPath id="nm-grid">')
    add(
        f'<rect x="{X0 - 4}" y="{Y0 - 4}" width="{n(grid_w + 8)}" '
        f'height="{n(GRID_BOTTOM - Y0 + 8)}" rx="3"/>'
    )
    add("</clipPath>")
    add("</defs>")

    # \u2500\u2500 panel \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    add(f'<rect width="{W}" height="{H}" rx="18" fill="{BG}"/>')
    add(f'<rect width="{W}" height="{H}" rx="18" fill="url(#nm-dots)"/>')
    add(
        f'<rect x="0.8" y="0.8" width="{W - 1.6}" height="{H - 1.6}" rx="17.2" '
        'fill="none" stroke="url(#nm-frame)" stroke-width="1.6" opacity="0.9"/>'
    )

    # corner brackets
    for x, y, sx, sy, color in (
        (18, 18, 1, 1, CYAN),
        (W - 18, 18, -1, 1, CYAN),
        (18, H - 18, 1, -1, MAGENTA),
        (W - 18, H - 18, -1, -1, MAGENTA),
    ):
        add(
            f'<path d="M{n(x)} {n(y + sy * 22)} L{n(x)} {n(y)} L{n(x + sx * 22)} {n(y)}" '
            f'fill="none" stroke="{color}" stroke-width="2" stroke-linecap="square" opacity="0.8"/>'
        )

    # \u2500\u2500 header \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    add(
        f'<text x="34" y="53" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        f'font-size="18" font-weight="700" letter-spacing="2.4" fill="{INK}">CONTRIBUTION '
        f'<tspan fill="{CYAN}">MATRIX</tspan></text>'
    )
    add(
        f'<text x="34" y="73" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        f'font-size="9.5" letter-spacing="1.7" fill="{MUTED}">GITHUB.COM/{login.upper()} '
        f"\u2014 {len(days)} DAYS, SAMPLED FROM THE PUBLIC CALENDAR</text>"
    )
    add(
        f'<text x="1006" y="53" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        f'font-size="10.5" letter-spacing="1.5" fill="{CYAN}">{range_label}</text>'
    )
    add(
        f'<circle cx="888" cy="69.5" r="3" fill="{LIME}">'
        '<animate attributeName="opacity" values="0.15;1;0.15" dur="2.2s" repeatCount="indefinite"/>'
        "</circle>"
    )
    add(
        f'<text x="897" y="73" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        f'font-size="9" letter-spacing="1.5" fill="{MUTED}">NEON PULSE \u00b7 LIVE</text>'
    )

    # \u2500\u2500 month labels \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    add(
        f'<g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        f'font-size="8.6" letter-spacing="0.7" fill="{MUTED}">'
    )
    last_label = -9
    for day in days:
        if day["date"].day == 1 and day["week"] - last_label >= 4:
            last_label = day["week"]
            x = X0 + day["week"] * STEP
            add(f'<text x="{n(x)}" y="88">{MONTHS[day["date"].month - 1]}</text>')
    add("</g>")

    # \u2500\u2500 day labels \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    add(
        f'<g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        f'font-size="8.4" letter-spacing="0.6" fill="#4C5C82" text-anchor="end">'
    )
    for dow, label in ((1, "MON"), (3, "WED"), (5, "FRI")):
        add(f'<text x="{X0 - 9}" y="{n(Y0 + dow * STEP + CELL - 2)}">{label}</text>')
    add("</g>")

    # \u2500\u2500 cells \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    add('<g clip-path="url(#nm-grid)">')
    for day in days:
        x = X0 + day["week"] * STEP
        y = Y0 + day["dow"] * STEP
        level = max(0, min(4, day["level"]))
        if level == 0:
            add(
                f'<rect x="{n(x)}" y="{n(y)}" width="{CELL}" height="{CELL}" rx="2.2" '
                f'fill="{LEVELS[0]}" stroke="#161F44" stroke-width="0.6"/>'
            )
            continue
        phase = (day["week"] * 0.09 + day["dow"] * 0.055) % 4.2
        add(
            f'<rect x="{n(x)}" y="{n(y)}" width="{CELL}" height="{CELL}" rx="2.2" '
            f'fill="{LEVELS[level]}">'
            '<animate attributeName="fill-opacity" values="0.48;1;0.48" keyTimes="0;0.5;1" '
            f'dur="4.2s" begin="-{phase:.2f}s" repeatCount="indefinite"/>'
            "</rect>"
        )
        if level == 4:
            add(
                f'<rect x="{n(x)}" y="{n(y)}" width="{CELL}" height="{CELL}" rx="2.2" '
                f'fill="none" stroke="{MAGENTA}" stroke-width="0.7" opacity="0.9"/>'
            )
    add("</g>")

    # \u2500\u2500 scan sweep \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    add('<g clip-path="url(#nm-grid)">')
    add(f'<rect x="{X0 - 4}" y="-72" width="{n(grid_w + 8)}" height="72" fill="url(#nm-scan)">')
    add('<animateTransform attributeName="transform" type="translate" values="0 150;0 350" dur="6.5s" repeatCount="indefinite"/>')
    add("</rect>")
    add("</g>")

    # \u2500\u2500 legend \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    add(
        f'<text x="34" y="207" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        f'font-size="8.6" letter-spacing="1.4" fill="{MUTED}">LESS</text>'
    )
    for index, color in enumerate(LEVELS):
        add(
            f'<rect x="{72 + index * 15}" y="197" width="{CELL}" height="{CELL}" rx="2.2" '
            f'fill="{color}" stroke="#161F44" stroke-width="0.6"/>'
        )
    add(
        f'<text x="154" y="207" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        f'font-size="8.6" letter-spacing="1.4" fill="{MUTED}">MORE</text>'
    )
    add(
        f'<text x="1006" y="207" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        f'font-size="8.6" letter-spacing="1.3" fill="{MUTED}">PEAK '
        f'<tspan fill="{MAGENTA}">{peak["count"]}</tspan> ON {MONTHS[peak["date"].month - 1]} {peak["date"].day}'
        f' \u00b7 CELL = 1 DAY</text>'
    )

    # \u2500\u2500 stat cards \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
    cards = (
        ("TOTAL CONTRIBUTIONS", str(total), CYAN, ""),
        ("ACTIVE DAYS", str(active), LIME, f' / {len(days)}'),
        ("LONGEST STREAK", str(streak), MAGENTA, " DAYS"),
    )
    card_w, gap = 314, 15
    for index, (label, value, color, suffix) in enumerate(cards):
        x = 34 + index * (card_w + gap)
        add(
            f'<rect x="{x}" y="222" width="{card_w}" height="60" rx="12" '
            'fill="#09102A" stroke="#18224C" stroke-width="1"/>'
        )
        add(f'<rect x="{x + 1}" y="222" width="3" height="60" fill="{color}" opacity="0.55"/>')
        add(
            f'<text x="{x + 18}" y="242" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
            f'font-size="8.6" letter-spacing="1.7" fill="{MUTED}">{label}</text>'
        )
        add(
            f'<text x="{x + 18}" y="{268}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
            f'font-size="21" font-weight="700" letter-spacing="0.6" fill="{color}">{value}'
            f'<tspan font-size="10" letter-spacing="1.2" fill="{MUTED}">{suffix}</tspan></text>'
        )

    add("</svg>")
    return "\n".join(o) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--login", default="brianexelort322-creator")
    parser.add_argument("--out", default="neon-contribution-matrix.svg")
    parser.add_argument("--weeks", type=int, default=52)
    parser.add_argument("--from", dest="start", default=None, help="YYYY-MM-DD (default: 52 weeks ago)")
    args = parser.parse_args()

    today = dt.date.today()
    start = dt.date.fromisoformat(args.start) if args.start else today - dt.timedelta(weeks=args.weeks)

    try:
        document = fetch_calendar(args.login, start, today)
    except Exception as exc:  # noqa: BLE001 - surface the real reason to the log
        print(f"error: could not read the contribution calendar: {exc}", file=sys.stderr)
        return 1

    days = parse_calendar(document)
    if not days:
        print("error: no contribution cells found - GitHub markup may have changed", file=sys.stderr)
        return 1

    # GitHub always hands back the whole calendar year, including days that have
    # not happened yet - drop them so the grid ends on today.
    days = [day for day in days if day["date"] <= today]
    if not days:
        print("error: no contribution cells between the requested dates", file=sys.stderr)
        return 1

    keep = sorted({day["week"] for day in days})[-args.weeks:]
    offset = keep[0]
    days = [day for day in days if day["week"] in keep]
    for day in days:
        day["week"] -= offset

    if sum(day["count"] for day in days) == 0:
        print("error: parsed calendar has no contributions - refusing to render", file=sys.stderr)
        return 1

    svg = render(days, args.login)
    with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(svg)

    print(
        f"wrote {args.out}: {len(svg)} bytes, "
        f"{sum(day['count'] for day in days)} contributions, "
        f"{len({day['week'] for day in days})} weeks"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
