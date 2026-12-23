#!/usr/bin/env python3
"""Claude Code status line: session facts, context and usage limits.

Claude Code sends session data as JSON on stdin and shows whatever is printed.
See docs/architecture.md for the design.
"""
import json
import math
import os
import subprocess
import sys
import time
import unicodedata

WARN_AT = 70  # percent used: bar turns yellow, and /compact is suggested for context
CRIT_AT = 90  # percent used: bar turns red, and /compact is urged for context
COST_STEPS = (5, 10, 20)  # dollars: cost turns yellow, orange, red
COLD_TOKENS = 50_000  # cold cache: suggest a new session from this many tokens to re-cache
BAR = 10  # cells in every bar
MAX_NAME = 36  # longest directory, branch or session name shown, in columns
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


def shade(code):
    return f"\033[38;5;{code}m"


# How much is used or spent, and warnings.
GREEN, YELLOW, ORANGE, RED = shade(143), shade(214), shade(208), shade(203)  # olive to soft red
# One warm colour per field; its label is the faint form of the same colour.
COLOURS = {
    "model": shade(173),  # terracotta
    "directory": shade(222),  # soft gold
    "branch": shade(175),  # dusty pink
    "session": shade(181),  # rose beige
    "cache": shade(216),  # peach
    "name": shade(182),  # pale mauve
    "Context": shade(174),  # dusty rose
    "5-hour": shade(180),  # tan
    "Week": shade(176),  # orchid
    "advice": shade(223),  # cream
}
EFFORT_COLOURS = {
    "low": shade(187),  # sand
    "medium": shade(179),  # gold
    "high": shade(209),  # coral
    "xhigh": shade(168),  # deep rose
    "max": BOLD + shade(198),  # hot pink
}
OTHER_EFFORT = shade(137)  # a level this script doesn't know yet
LINES = DIM + shade(138)  # dividers and empty bar cells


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

def text_width(string):
    """Terminal columns used: wide characters take two, combining marks none."""
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1
               for c in string)


def width(row):
    return sum(text_width(part) for part, _ in row)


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


def shorten(name):
    """Keep the start of a long name."""
    if text_width(name) <= MAX_NAME:
        return name
    while text_width(name) > MAX_NAME - 1:
        name = name[:-1]
    return name + "…"


def short_path(path, home):
    """Write the home folder as ~ and keep the end of a long path."""
    if home and (path == home or path.startswith(home.rstrip("/") + "/")):
        path = "~" + path[len(home.rstrip("/")):]
    if text_width(path) <= MAX_NAME:
        return path
    while text_width(path) > MAX_NAME - 1:
        path = path[1:]
    slash = path.find("/")
    return "…" + (path[slash:] if 0 <= slash < len(path) - 1 else path)


def directory(data):
    return get(data, "workspace", "current_dir") or get(data, "cwd")


def git_branch(folder):
    """(name, "branch"), (short id, "commit") if no branch is checked out, or None."""
    if not isinstance(folder, str) or not folder:
        return None
    for kind, *command in (("branch", "branch", "--show-current"),
                           ("commit", "rev-parse", "--short", "HEAD")):
        try:
            done = subprocess.run(["git", "-C", folder, *command], capture_output=True,
                                  stdin=subprocess.DEVNULL, timeout=1)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"statusline: git failed: {error}", file=sys.stderr)
            return None
        if done.returncode:
            return None
        if name := text(done.stdout.decode(errors="replace")):
            return name, kind
    return None


def colour_for(used):
    return RED if used >= CRIT_AT else YELLOW if used >= WARN_AT else GREEN


def cost_colour(cost):
    steps_passed = sum(round(cost, 2) >= step for step in COST_STEPS)
    return (GREEN, YELLOW, ORANGE, RED)[steps_passed]


def bar(used):
    """Nearest cell, but empty only at 0% and full only at 100%."""
    if not used:
        return [("─" * BAR, LINES)]
    filled = BAR if used == 100 else min(BAR - 1, max(1, round(used * BAR / 100)))
    return [("━" * filled, colour_for(used)), ("─" * (BAR - filled), LINES)]


def limit(data, name, now):
    """(percent used, seconds until reset) for one usage window."""
    used = percent(get(data, "rate_limits", name, "used_percentage"))
    resets_at = number(get(data, "rate_limits", name, "resets_at"))
    if resets_at is None:
        return used, None
    if resets_at <= now:
        return None, None  # the window has reset, so the old figure is wrong
    return used, resets_at - now


def cache_is_warm(data, now):
    """True or False, or None if caching is off or not reported."""
    cache = get(data, "prompt_cache")
    warm = get(cache, "warm")
    if not isinstance(warm, bool) or get(cache, "caching_observed") is False:
        return None
    expires_at = number(get(cache, "expires_at"))
    return warm and (expires_at is None or expires_at > now)


def cache_state(data, now):
    """The prompt cache as a row fragment, or None if there is nothing to report."""
    warm = cache_is_warm(data, now)
    if warm is None:
        return None
    colour = COLOURS["cache"]
    if not warm:
        return [("cache ", DIM + colour), ("cold", YELLOW)]
    expires_at = number(get(data, "prompt_cache", "expires_at"))
    row = [("cache ", DIM + colour), ("warm", colour)]
    if expires_at is not None:
        row.append((f" {duration(expires_at - now)}", colour))
    return row


def advice(data, now):
    """What to do about a full or cold context: action and reason, or nothing."""
    used = percent(get(data, "context_window", "used_percentage"))
    tokens = number(get(data, "prompt_cache", "recache_tokens_if_cold")) or 0
    if used is None:
        return []
    colour = COLOURS["advice"]
    if used >= CRIT_AT:
        return [[("→ Run /compact now", BOLD + RED)], [("context is nearly full", colour)]]
    if cache_is_warm(data, now) is False and tokens >= COLD_TOKENS:
        return [[("→ New task? Start fresh with /clear", BOLD + YELLOW)],
                [(f"cache is cold, {tokens / 1000:.0f}k tokens to redo", colour)]]
    if used >= WARN_AT:
        return [[("→ Run /compact soon", BOLD + YELLOW)], [("or /clear for a new task", colour)]]
    return []


def details(data, now, branch, home):
    """Session facts, one row fragment each."""
    effort = text(get(data, "effort", "level"))
    cost = number(get(data, "cost", "total_cost_usd"))
    elapsed = number(get(data, "cost", "total_duration_ms"))
    name = text(get(data, "session_name"))

    model = [(text(get(data, "model", "display_name")) or "Claude", BOLD + COLOURS["model"])]
    if effort:
        model += [(" · ", LINES), (f"{effort} effort", EFFORT_COLOURS.get(effort, OTHER_EFFORT))]
    items = [model]
    if folder := text(directory(data)):
        items.append([(short_path(folder, home), COLOURS["directory"])])
    if branch:
        ref, kind = branch
        items.append([(shorten(ref), COLOURS["branch"]), (f" {kind}", DIM + COLOURS["branch"])])
    if cost is not None:
        items.append([(f"≈${cost:.2f}", BOLD + cost_colour(cost)), (" cost", DIM + cost_colour(cost))])
    if elapsed is not None:
        items.append([(duration(elapsed / 1000), COLOURS["session"]), (" session", DIM + COLOURS["session"])])
    if cache := cache_state(data, now):
        items.append(cache)
    if name:
        items.append([(f"“{shorten(name)}”", COLOURS["name"])])
    return items


def pad(row, cells):
    return row + [(" " * (cells - width(row)), "")]


def card(label, used, aligned=True):
    """Label, bar and percent used; always CARD wide if aligned."""
    shown = UNKNOWN if used is None else f"{used}%"
    style = LINES if used is None else BOLD + colour_for(used)
    colour = COLOURS[label]
    if aligned:
        label, shown = f"{label:<{LABEL}}", f"{shown:>4}"
    return [(f"{label} ", colour), *bar(used), (f" {shown}", style)]


def remaining(label, used, left_seconds, aligned=False):
    colour = COLOURS[label]
    if used is None:
        return [("no data yet", DIM + colour)]
    row = [(f"{100 - used}% left", colour)]
    if left_seconds is not None:
        row = pad(row, LEFT) if aligned else row
        row = row + [(f"  ↻ {duration(left_seconds)}", DIM + colour)]
    return row


def columns_of(cells, size):
    """Join cells into one row, padding all but the last to the same size."""
    row = []
    for cell in cells[:-1]:
        row += pad(cell, size) + [(GAP, LINES)]
    return row + cells[-1]


def flow(items, room):
    """Fill each row left to right; start a new one only when the next item won't fit."""
    rows = []
    for item in items:
        if rows and width(rows[-1]) + len(DIVIDER) + width(item) <= room:
            rows[-1] += [(DIVIDER, LINES)] + item
        else:
            rows.append(list(item))
    return rows


def render(data, columns, now, branch=None, home=None):
    room = columns - MARGIN
    meters = [
        ("Context", percent(get(data, "context_window", "used_percentage")), None),
        ("5-hour", *limit(data, "five_hour", now)),
        ("Week", *limit(data, "seven_day", now)),
    ]

    def full(aligned):
        return [card(label, used, aligned) + [("  ", "")] + remaining(label, used, seconds, aligned)
                for label, used, seconds in meters]

    if room >= ONE_ROW:  # all on one row, evenly spaced
        body = flow(full(aligned=False), room)
    elif room >= CARD * 3 + len(GAP) * 2:  # a grid, with "left" under each bar
        body = [columns_of([card(label, used) for label, used, _ in meters], CARD),
                columns_of([remaining(*m) for m in meters], CARD)]
    else:  # one meter per row
        body = full(aligned=True)
    return [paint(row) for row in flow(details(data, now, branch, home), room) + body
            + flow(advice(data, now), room)]


def demo(now):
    return {
        "model": {"display_name": "Opus 5.6"},
        "effort": {"level": "high"},
        "session_name": "Fix login bug",
        "prompt_cache": {"warm": True, "caching_observed": True, "expires_at": now + 3_150},
        "workspace": {"current_dir": "/home/you/projects/my-app"},
        "cost": {"total_cost_usd": 1.84, "total_duration_ms": 2_520_000},
        "context_window": {"used_percentage": 78},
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
        print("\n".join(render(demo(now), terminal_columns(), now, ("main", "branch"), "/home/you")))
        return
    try:
        data = json.loads(sys.stdin.buffer.read())
    except (ValueError, RecursionError) as error:
        print(f"statusline: unreadable input: {error}", file=sys.stderr)
        print("status line: could not read Claude Code's data")
        return
    print("\n".join(render(data, terminal_columns(), now, git_branch(directory(data)),
                           os.path.expanduser("~"))))


if __name__ == "__main__":
    main()
