#!/usr/bin/env python3
"""Claude Code status line: model, effort, cost, context and usage limits.

Claude Code sends session data as JSON on stdin and shows whatever is printed.
See docs/architecture.md for the design.
"""
import json
import math
import os
import sys
import time

WARN_AT = 70  # percent used: bar turns yellow
CRIT_AT = 90  # percent used: bar turns red
BAR = 10  # cells in every bar
MARGIN = 4  # columns Claude Code needs for its own spacing
GAP = " │ "  # between grid columns
DIVIDER = "  │  "  # between items that share a row
UNKNOWN = "–"

# Fixed widths for the grid, so its columns stay put while the numbers change.
LABEL = 7  # "Context"
CARD = LABEL + 1 + BAR + 5  # label, bar, "100%"
LEFT = 9  # "100% left"
# The widest the one-row layout gets: "Context", "5-hour" and "Week" at 100%, "↻ 23h 59m" twice.
ONE_ROW = (7 + 6 + 4) + 3 * (1 + BAR + 5 + 2 + LEFT) + 2 * (2 + 9) + 2 * len(DIVIDER)

RESET, DIM, BOLD = "\033[0m", "\033[2m", "\033[1m"
GREEN, YELLOW, RED = "\033[32m", "\033[33m", "\033[31m"
CYAN = "\033[36m"


# --- reading fields: anything missing or malformed becomes None ---

def get(data, *path):
    for key in path:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def number(value):
    """A finite, non-negative number, else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        value = float(value)
    except OverflowError:
        return None
    return value if math.isfinite(value) and value >= 0 else None


def text(value):
    """A printable one-line string, else None."""
    if not isinstance(value, str):
        return None
    return "".join(c for c in value if c.isprintable()).strip() or None


def percent(value):
    value = number(value)
    return None if value is None else min(100, round(value))


# --- formatting: a row is a list of (text, style) so width ignores colours ---

def width(row):
    return sum(len(part) for part, _ in row)


def paint(row):
    return "".join(f"{style}{part}{RESET}" if style else part for part, style in row)


def duration(seconds):
    minutes = int(seconds // 60)
    if minutes < 1:
        return "<1m"
    days, hours, mins = minutes // 1440, minutes // 60 % 24, minutes % 60
    if days:
        return f"{days}d {hours}h"
    return f"{hours}h {mins}m" if hours else f"{mins}m"


def colour_for(used):
    return RED if used >= CRIT_AT else YELLOW if used >= WARN_AT else GREEN


def bar(used):
    """Nearest cell, but empty only at 0% and full only at 100%."""
    if not used:
        return [("─" * BAR, DIM)]
    filled = BAR if used == 100 else min(BAR - 1, max(1, round(used * BAR / 100)))
    return [("━" * filled, colour_for(used)), ("─" * (BAR - filled), DIM)]


def limit(data, name, now):
    """(percent used, seconds until reset) for one usage window."""
    used = percent(get(data, "rate_limits", name, "used_percentage"))
    resets_at = number(get(data, "rate_limits", name, "resets_at"))
    if resets_at is None:
        return used, None
    if resets_at <= now:
        return None, None  # the window has reset, so the old figure is wrong
    return used, resets_at - now


def details(data):
    """Session facts, one row fragment each."""
    effort = text(get(data, "effort", "level"))
    cost = number(get(data, "cost", "total_cost_usd"))
    elapsed = number(get(data, "cost", "total_duration_ms"))
    version = text(get(data, "version"))

    model = [(text(get(data, "model", "display_name")) or "Claude", BOLD + CYAN)]
    if effort:
        model.append((f" · {effort} effort", ""))
    items = [model]
    if cost is not None:
        items.append([(f"≈${cost:.2f}", BOLD), (" cost", DIM)])
    if elapsed is not None:
        items.append([(duration(elapsed / 1000), ""), (" session", DIM)])
    if version:
        items.append([(f"v{version}", DIM)])
    return items


def pad(row, cells):
    return row + [(" " * (cells - width(row)), "")]


def card(label, used, aligned=True):
    """Label, bar and percent used; always CARD wide if aligned."""
    shown = UNKNOWN if used is None else f"{used}%"
    style = DIM if used is None else BOLD + colour_for(used)
    if aligned:
        label, shown = f"{label:<{LABEL}}", f"{shown:>4}"
    return [(f"{label} ", ""), *bar(used), (f" {shown}", style)]


def remaining(used, left_seconds, aligned=False):
    if used is None:
        return [("no data yet", DIM)]
    row = [(f"{100 - used}% left", DIM)]
    if left_seconds is not None:
        row = pad(row, LEFT) if aligned else row
        row = row + [(f"  ↻ {duration(left_seconds)}", DIM)]
    return row


def columns_of(cells, size):
    """Join cells into one row, padding all but the last to the same size."""
    row = []
    for cell in cells[:-1]:
        row += pad(cell, size) + [(GAP, DIM)]
    return row + cells[-1]


def flow(items, room):
    """Fill each row left to right; start a new one only when the next item won't fit."""
    rows = []
    for item in items:
        if rows and width(rows[-1]) + len(DIVIDER) + width(item) <= room:
            rows[-1] += [(DIVIDER, DIM)] + item
        else:
            rows.append(list(item))
    return rows


def render(data, columns, now):
    room = columns - MARGIN
    meters = [
        ("Context", percent(get(data, "context_window", "used_percentage")), None),
        ("5-hour", *limit(data, "five_hour", now)),
        ("Week", *limit(data, "seven_day", now)),
    ]

    def full(aligned):
        return [card(label, used, aligned) + [("  ", "")] + remaining(used, seconds, aligned)
                for label, used, seconds in meters]

    if room >= ONE_ROW:  # all on one row, evenly spaced
        body = flow(full(aligned=False), room)
    elif room >= CARD * 3 + len(GAP) * 2:  # a grid, with "left" under each bar
        body = [columns_of([card(label, used) for label, used, _ in meters], CARD),
                columns_of([remaining(used, seconds) for _, used, seconds in meters], CARD)]
    else:  # one meter per row
        body = full(aligned=True)
    return [paint(row) for row in flow(details(data), room) + body]


def demo(now):
    return {
        "model": {"display_name": "Opus 5.6"},
        "effort": {"level": "high"},
        "version": "2.1.357",
        "cost": {"total_cost_usd": 1.84, "total_duration_ms": 2_520_000},
        "context_window": {"used_percentage": 42},
        "rate_limits": {
            "five_hour": {"used_percentage": 74, "resets_at": now + 7_830},
            "seven_day": {"used_percentage": 91, "resets_at": now + 273_630},
        },
    }


def terminal_columns():
    try:
        columns = int(os.environ.get("COLUMNS", ""))
    except ValueError:
        return 80
    return columns if columns > 0 else 80


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    now = time.time()
    if sys.argv[1:] == ["--demo"]:
        print("\n".join(render(demo(now), terminal_columns(), now)))
        return
    try:
        data = json.loads(sys.stdin.buffer.read())
    except (ValueError, RecursionError) as error:
        print(f"statusline: unreadable input: {error}", file=sys.stderr)
        print("status line: could not read Claude Code's data")
        return
    print("\n".join(render(data, terminal_columns(), now)))


if __name__ == "__main__":
    main()
