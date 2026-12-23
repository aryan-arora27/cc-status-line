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
MAX_NAME = 30  # longest directory, branch or session name shown, in columns
MARGIN = 4  # columns Claude Code needs for its own spacing
GAP = " │ "  # between grid columns
DIVIDER = "  │  "  # between items that share a row
UNKNOWN = "–"
EIGHTHS = ("", "▏", "▎", "▍", "▌", "▋", "▊", "▉")  # partly filled blocks

# Fixed widths for the grid, so its columns stay put while the numbers change.
LABEL = 7  # "Context"
CARD = LABEL + 1 + BAR + 5  # label, bar, "100%"
LEFT = 9  # "100% left"
# The widest the one-row layout gets: "Context", "5-hour" and "Week" at 100%, "↻ 23h 59m" twice.
ONE_ROW = (7 + 6 + 4) + 3 * (1 + BAR + 5 + 2 + LEFT) + 2 * (2 + 9) + 2 * len(DIVIDER)

RESET, BOLD = "\033[0m", "\033[1m"


def shade(code):
    return f"\033[38;5;{code}m"


# How much is used or spent, and warnings.
GREEN, YELLOW, ORANGE, RED = shade(114), shade(220), shade(215), shade(210)
# One colour per field, bright enough to read on Ubuntu's default purple background.
COLOURS = {
    "directory": shade(229),  # pale yellow
    "branch": shade(156),  # light green
    "changed": shade(218),  # pink
    "cache": shade(159),  # pale aqua
    "name": shade(225),  # pale pink
    "Context": shade(117),  # sky blue
    "5-hour": shade(223),  # peach
    "Week": shade(183),  # lavender
    "advice": shade(255),  # white
}
MODEL = "\033[36m"  # cyan
EFFORT_COLOURS = {
    "low": shade(71),  # green
    "medium": shade(33),  # blue
    "high": shade(135),  # purple
    "xhigh": shade(170),  # orchid
    "max": BOLD + shade(199),  # hot pink
}
OTHER_EFFORT = shade(252)  # a level this script doesn't know yet
LINES = shade(246)  # dividers and the empty part of thin bars
TRACK = "\033[48;5;239m"  # grey background of solid bars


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


def folder_name(path, home):
    """The last part of the path, or ~ for the home folder."""
    path = path.rstrip("/") or "/"
    if home and path == home.rstrip("/"):
        return "~"
    return path.rsplit("/", 1)[-1] or path


def directory(data):
    return get(data, "workspace", "current_dir") or get(data, "cwd")


def run_git(folder, *args):
    """Output of a git command, or None if it fails or takes over a second."""
    # No optional locks: a refresh must never block a git command the user is running.
    # No fsmonitor: it can name a program to run in the repository's own settings.
    command = ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", folder, *args]
    try:
        done = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, timeout=1)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"statusline: git failed: {error}", file=sys.stderr)
        return None
    return None if done.returncode else done.stdout.decode(errors="replace")


def git_state(folder):
    """(branch, or short commit if none is checked out; changed files or None), or None."""
    if not isinstance(folder, str) or not folder:
        return None
    branch = run_git(folder, "branch", "--show-current")
    if branch is None:
        return None
    ref = text(branch)
    if not ref:
        commit = text(run_git(folder, "rev-parse", "--short", "HEAD"))
        if not commit:
            return None
        ref = f"commit {commit}"
    status = run_git(folder, "status", "--porcelain")
    return ref, None if status is None else len(status.splitlines())


def colour_for(used):
    return RED if used >= CRIT_AT else YELLOW if used >= WARN_AT else GREEN


def cost_colour(cost):
    steps_passed = sum(round(cost, 2) >= step for step in COST_STEPS)
    return (GREEN, YELLOW, ORANGE, RED)[steps_passed]


def steps(used, count):
    """How many of count steps to fill: none only at 0%, all only at 100%."""
    if not used or used == 100:
        return count if used else 0
    return min(count - 1, max(1, round(used * count / 100)))


def solid_bar(used):
    """Smooth blocks on a grey track; the last block fills in eighths."""
    whole, eighths = divmod(steps(used, BAR * 8), 8)
    filled = "█" * whole + EIGHTHS[eighths]
    row = [(filled, TRACK + colour_for(used))] if filled else []
    if len(filled) < BAR:
        row.append((" " * (BAR - len(filled)), TRACK))
    return row


def thin_bar(used):
    """A line, for meters stacked on adjacent rows, where solid bars would touch."""
    filled = steps(used, BAR)
    row = [("━" * filled, colour_for(used))] if filled else []
    if filled < BAR:
        row.append(("─" * (BAR - filled), LINES))
    return row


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
        return [("cache ", colour), ("cold", YELLOW)]
    expires_at = number(get(data, "prompt_cache", "expires_at"))
    row = [("cache ", colour), ("warm", colour)]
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


def details(data, now, git, home):
    """Session facts, one row fragment each."""
    effort = text(get(data, "effort", "level"))
    cost = number(get(data, "cost", "total_cost_usd"))
    name = text(get(data, "session_name"))

    model = [(text(get(data, "model", "display_name")) or "Claude", BOLD + MODEL)]
    if effort:
        model += [(" · ", LINES), (f"{effort} effort", EFFORT_COLOURS.get(effort, OTHER_EFFORT))]
    items = [model]
    if folder := text(directory(data)):
        items.append([(shorten(folder_name(folder, home)), COLOURS["directory"])])
    if git:
        ref, changed = git
        items.append([(shorten(ref), COLOURS["branch"])])
        if changed:
            items[-1] += [(" · ", LINES), (f"{changed} changed", COLOURS["changed"])]
    if cost is not None:
        items.append([(f"≈${cost:.2f}", BOLD + cost_colour(cost))])
    if cache := cache_state(data, now):
        items.append(cache)
    if name:
        items.append([(f"“{shorten(name)}”", COLOURS["name"])])
    return items


def pad(row, cells):
    return row + [(" " * (cells - width(row)), "")]


def card(label, used, aligned=True, bar=solid_bar):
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
        return [("no data yet", colour)]
    row = [(f"{100 - used}% left", colour)]
    if left_seconds is not None:
        row = pad(row, LEFT) if aligned else row
        row = row + [(f"  ↻ {duration(left_seconds)}", colour)]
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


def render(data, columns, now, git=None, home=None):
    room = columns - MARGIN
    meters = [
        ("Context", percent(get(data, "context_window", "used_percentage")), None),
        ("5-hour", *limit(data, "five_hour", now)),
        ("Week", *limit(data, "seven_day", now)),
    ]

    def full(aligned, bar):
        return [card(label, used, aligned, bar) + [("  ", "")] + remaining(label, used, seconds, aligned)
                for label, used, seconds in meters]

    if room >= ONE_ROW:  # all on one row, evenly spaced
        body = flow(full(aligned=False, bar=solid_bar), room)
    elif room >= CARD * 3 + len(GAP) * 2:  # a grid, with "left" under each bar
        body = [columns_of([card(label, used) for label, used, _ in meters], CARD),
                columns_of([remaining(*m) for m in meters], CARD)]
    else:  # one meter per row
        body = full(aligned=True, bar=thin_bar)
    return [paint(row) for row in flow(details(data, now, git, home), room) + body
            + flow(advice(data, now), room)]


def demo(now):
    return {
        "model": {"display_name": "Opus 5.6"},
        "effort": {"level": "high"},
        "session_name": "Fix login bug",
        "prompt_cache": {"warm": True, "caching_observed": True, "expires_at": now + 3_150},
        "workspace": {"current_dir": "/home/you/projects/my-app"},
        "cost": {"total_cost_usd": 1.84},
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
        print("\n".join(render(demo(now), terminal_columns(), now, ("main", 3), "/home/you")))
        return
    try:
        data = json.loads(sys.stdin.buffer.read())
    except (ValueError, RecursionError) as error:
        print(f"statusline: unreadable input: {error}", file=sys.stderr)
        print("status line: could not read Claude Code's data")
        return
    print("\n".join(render(data, terminal_columns(), now, git_state(directory(data)),
                           os.path.expanduser("~"))))


if __name__ == "__main__":
    main()
