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

# Defaults. To change one, put it in config.json next to this file (see docs/configuration.md).
SETTINGS = {
    "theme": "dark",  # "dark" or "light", to suit the terminal's background
    "warn_at": 70,  # percent used: bar turns yellow, and /compact is suggested for context
    "crit_at": 90,  # percent used: bar turns red, and /compact is urged for context
    "cost_steps": [5, 10, 20],  # dollars: cost turns yellow, orange, red
    "cold_tokens": 50000,  # cold cache: suggest a new session from this many tokens to re-cache
    "max_name": 30,  # longest directory, branch or session name shown, in columns
}

BAR = 10  # cells in every bar
MARGIN = 4  # columns Claude Code needs for its own spacing
GAP = " │ "  # between grid columns
DIVIDER = "  │  "  # between items that share a row
UNKNOWN = "–"
EIGHTHS = ("", "▏", "▎", "▍", "▌", "▋", "▊", "▉")  # partly filled blocks

# Fixed widths for the grid, so its columns stay put while the numbers change.
LABEL = 7  # "Context"
CARD = LABEL + 1 + BAR + 5  # label, bar, "100%"
LEFT = 9  # "100% left"
AMOUNTS = 20  # "135k used, 265k left"
RESET_TIME = 11  # "  ↻ 23h 59m"

RESET, BOLD = "\033[0m", "\033[1m"


def shade(code):
    return f"\033[38;5;{code}m"


THEMES = {
    "dark": {
        # How much is used or spent, and warnings.
        "green": shade(114), "yellow": shade(220), "orange": shade(215), "red": shade(210),
        # One colour per field.
        "model": "\033[36m",  # cyan
        "directory": shade(229),  # pale yellow
        "branch": shade(156),  # light green
        "changed": shade(218),  # pink
        "cache": shade(159),  # pale aqua
        "name": shade(225),  # pale pink
        "Context": shade(117),  # sky blue
        "5-hour": shade(223),  # peach
        "Week": shade(183),  # lavender
        "Spend": shade(194),  # pale mint
        "advice": shade(255),  # white
        "low effort": shade(71),  # green
        "medium effort": shade(33),  # blue
        "high effort": shade(135),  # purple
        "xhigh effort": shade(170),  # orchid
        "max effort": BOLD + shade(199),  # hot pink
        "other effort": shade(252),  # a level this script doesn't know yet
        "lines": shade(246),  # dividers and the empty part of thin bars
        "track": "\033[48;5;239m",  # background of solid bars
    },
    "light": {
        "green": shade(22), "yellow": shade(94), "orange": shade(130), "red": shade(160),
        "model": shade(24),
        "directory": shade(58),
        "branch": shade(28),
        "changed": shade(162),
        "cache": shade(23),
        "name": shade(90),
        "Context": shade(25),
        "5-hour": shade(88),
        "Week": shade(55),
        "Spend": shade(95),
        "advice": shade(235),
        "low effort": shade(29),
        "medium effort": shade(27),
        "high effort": shade(92),
        "xhigh effort": shade(127),
        "max effort": BOLD + shade(161),
        "other effort": shade(238),
        "lines": shade(242),
        "track": "\033[48;5;252m",
    },
}
COLOURS = dict(THEMES["dark"])


# --- settings: a bad value is reported and its default kept ---

def valid(name, value):
    def is_number(v, low, high):
        return number(v) is not None and low <= v <= high

    if name == "theme":
        return isinstance(value, str) and value in THEMES
    if name in ("warn_at", "crit_at"):
        return is_number(value, 1, 100)
    if name == "cost_steps":
        return (isinstance(value, list) and len(value) == 3
                and all(number(v) is not None for v in value) and value == sorted(value))
    if name == "cold_tokens":
        return number(value) is not None
    return isinstance(value, int) and is_number(value, 8, 60)  # max_name


def load_settings(file):
    try:
        with open(file, encoding="utf-8-sig") as stream:
            chosen = json.load(stream)
        if not isinstance(chosen, dict):
            raise ValueError("it must be a JSON object")
    except FileNotFoundError:
        return
    except (OSError, ValueError, RecursionError) as error:
        print(f"statusline: ignoring {file}: {error}", file=sys.stderr)
        return
    for name, value in chosen.items():
        if name in SETTINGS and valid(name, value):
            SETTINGS[name] = value
        else:
            print(f"statusline: ignoring {name!r} in {file}: unknown name or bad value", file=sys.stderr)
    COLOURS.update(THEMES[SETTINGS["theme"]])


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


def token_count(tokens):
    if tokens < 1000:
        return f"{tokens:.0f}"
    thousands = round(tokens / 1000)
    return f"{thousands}k" if thousands < 1000 else f"{round(tokens / 1e6, 1):g}M"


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
    if text_width(name) <= SETTINGS["max_name"]:
        return name
    while text_width(name) > SETTINGS["max_name"] - 1:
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
    level = "red" if used >= SETTINGS["crit_at"] else "yellow" if used >= SETTINGS["warn_at"] else "green"
    return COLOURS[level]


def cost_colour(cost):
    steps_passed = sum(round(cost, 2) >= step for step in SETTINGS["cost_steps"])
    return COLOURS[("green", "yellow", "orange", "red")[steps_passed]]


def steps(used, count):
    """How many of count steps to fill: none only at 0%, all only at 100%."""
    if not used or used == 100:
        return count if used else 0
    return min(count - 1, max(1, round(used * count / 100)))


def solid_bar(used):
    """Smooth blocks on a grey track; the last block fills in eighths."""
    whole, eighths = divmod(steps(used, BAR * 8), 8)
    filled = "█" * whole + EIGHTHS[eighths]
    row = [(filled, COLOURS["track"] + colour_for(used))] if filled else []
    if len(filled) < BAR:
        row.append((" " * (BAR - len(filled)), COLOURS["track"]))
    return row


def thin_bar(used):
    """A line, for meters stacked on adjacent rows, where solid bars would touch."""
    filled = steps(used, BAR)
    row = [("━" * filled, colour_for(used))] if filled else []
    if filled < BAR:
        row.append(("─" * (BAR - filled), COLOURS["lines"]))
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


def context_limit(tokens, used, model_limit):
    """How many tokens 100% stands for, or None if that is unclear.

    Claude Code measures against its auto-compact window but doesn't send its size, only a
    whole percentage. That leaves a range of sizes; the real one is nearly always a round number.
    """
    if not used or used >= 100:
        return None
    low, high = tokens * 100 / (used + 0.5), min(model_limit, tokens * 100 / (used - 0.5))
    if low > high:
        return None
    likely = {size for size in (model_limit, *range(100_000, int(high) + 1, 100_000)) if low <= size <= high}
    if len(likely) > 1:
        return None  # too early to tell
    return likely.pop() if likely else tokens * 100 / used


def context_amounts(data):
    """"135k used, 265k left", or None if Claude Code didn't say."""
    used = percent(get(data, "context_window", "used_percentage"))
    model_limit = number(get(data, "context_window", "context_window_size"))
    parts = [get(data, "context_window", "current_usage", name)
             for name in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")]
    tokens = sum(number(part) or 0 for part in parts)
    if used is None or not tokens or not model_limit or tokens > model_limit:
        return None
    if used == 100:
        left = "0"
    else:
        size = context_limit(tokens, used, model_limit)
        left = f"{100 - used}%" if size is None else token_count(max(0, size - tokens))
    return f"{token_count(tokens)} used, {left} left"


def meters(data, now):
    """(label, percent used, seconds until reset, amounts) for each meter that applies to this account."""
    context = percent(get(data, "context_window", "used_percentage"))
    limits = {name: isinstance(get(data, "rate_limits", name), dict)
              for name in ("five_hour", "seven_day", "spend_limit")}
    found = [("Context", context, None, context_amounts(data))]
    # Only Claude subscriptions have these. Before the first reply nobody's are known, so
    # show them as unknown; after it, leave them out if none came.
    replied = context is not None or isinstance(get(data, "prompt_cache"), dict)
    if limits["five_hour"] or limits["seven_day"] or not (replied or limits["spend_limit"]):
        found += [("5-hour", *limit(data, "five_hour", now), None), ("Week", *limit(data, "seven_day", now), None)]
    if limits["spend_limit"]:  # set by some organisations
        found.append(("Spend", *limit(data, "spend_limit", now), None))
    return found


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
        return [("cache ", colour), ("cold", COLOURS["yellow"])]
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
    if used >= SETTINGS["crit_at"]:
        return [[("→ Run /compact now", BOLD + COLOURS["red"])], [("context is nearly full", colour)]]
    if cache_is_warm(data, now) is False and tokens >= SETTINGS["cold_tokens"]:
        return [[("→ New task? Start fresh with /clear", BOLD + COLOURS["yellow"])],
                [(f"cache is cold, {tokens / 1000:.0f}k tokens to redo", colour)]]
    if used >= SETTINGS["warn_at"]:
        return [[("→ Run /compact soon", BOLD + COLOURS["yellow"])], [("or /clear for a new task", colour)]]
    return []


def details(data, now, git, home):
    """Session facts, one row fragment each."""
    effort = text(get(data, "effort", "level"))
    cost = number(get(data, "cost", "total_cost_usd"))
    name = text(get(data, "session_name"))

    model = [(text(get(data, "model", "display_name")) or "Claude", BOLD + COLOURS["model"])]
    if effort:
        colour = COLOURS.get(f"{effort} effort", COLOURS["other effort"])
        model += [(" · ", COLOURS["lines"]), (f"{effort} effort", colour)]
    items = [model]
    if folder := text(directory(data)):
        items.append([(shorten(folder_name(folder, home)), COLOURS["directory"])])
    if git:
        ref, changed = git
        items.append([(shorten(ref), COLOURS["branch"])])
        if changed:
            items[-1] += [(" · ", COLOURS["lines"]), (f"{changed} changed", COLOURS["changed"])]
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
    style = COLOURS["lines"] if used is None else BOLD + colour_for(used)
    colour = COLOURS[label]
    if aligned:
        label, shown = f"{label:<{LABEL}}", f"{shown:>4}"
    return [(f"{label} ", colour), *bar(used), (f" {shown}", style)]


def remaining(label, used, left_seconds, amounts=None, aligned=False):
    colour = COLOURS[label]
    if used is None:
        return [("no data yet", colour)]
    row = [(amounts or f"{100 - used}% left", colour)]
    if left_seconds is not None:
        row = pad(row, LEFT) if aligned else row
        row = row + [(f"  ↻ {duration(left_seconds)}", colour)]
    return row


def columns_of(cells, size):
    """Join cells into one row, padding all but the last to the same size."""
    row = []
    for cell in cells[:-1]:
        row += pad(cell, size) + [(GAP, COLOURS["lines"])]
    return row + cells[-1]


def flow(items, room):
    """Fill each row left to right; start a new one only when the next item won't fit."""
    rows = []
    for item in items:
        if rows and width(rows[-1]) + len(DIVIDER) + width(item) <= room:
            rows[-1] += [(DIVIDER, COLOURS["lines"])] + item
        else:
            rows.append(list(item))
    return rows


def render(data, columns, now, git=None, home=None):
    room = columns - MARGIN
    shown = meters(data, now)
    # The widest each layout can get, so it doesn't change with the numbers.
    one_row = (sum(len(label) + 1 + BAR + 5 + 2 + (AMOUNTS if label == "Context" else LEFT + RESET_TIME)
                   for label, *_ in shown) + len(DIVIDER) * (len(shown) - 1))
    grid = CARD * len(shown) + len(GAP) * (len(shown) - 1)

    def full(aligned, bar):
        return [card(label, used, aligned, bar) + [("  ", "")] + remaining(label, used, seconds, amounts, aligned)
                for label, used, seconds, amounts in shown]

    if room >= one_row:  # all on one row, evenly spaced
        body = flow(full(aligned=False, bar=solid_bar), room)
    elif room >= grid:  # a grid, with "left" under each bar
        body = [columns_of([card(label, used) for label, used, *_ in shown], CARD),
                columns_of([remaining(*meter) for meter in shown], CARD)]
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
        "context_window": {"used_percentage": 78, "context_window_size": 1_000_000,
                           "current_usage": {"input_tokens": 312_000}},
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
    load_settings(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"))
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
