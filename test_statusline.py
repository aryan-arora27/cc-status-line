import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

import statusline as s

ROOT = Path(__file__).parent
NOW = 1_800_000_000


def session(**changes):
    data = {
        "model": {"display_name": "Opus 5.6"},
        "effort": {"level": "high"},
        "version": "2.1.357",
        "cost": {"total_cost_usd": 1.84, "total_duration_ms": 42 * 60_000},
        "context_window": {"used_percentage": 42},
        "rate_limits": {
            "five_hour": {"used_percentage": 23.5, "resets_at": NOW + 7800},
            "seven_day": {"used_percentage": 41.2, "resets_at": NOW + 273_600},
        },
    }
    data.update(changes)
    return data


def plain(data, columns=80):
    return [re.sub(r"\033\[\d+m", "", r) for r in s.render(data, columns, NOW)]


class Layout(unittest.TestCase):
    top = "Opus 5.6 · high effort  │  ≈$1.84 cost  │  42m session  │  v2.1.357"

    def test_wide(self):
        self.assertEqual(plain(session(), 134), [
            self.top,
            "Context ━━━━────── 42%  58% left  │  "
            "5-hour ━━──────── 24%  76% left  ↻ 2h 10m  │  "
            "Week ━━━━────── 41%  59% left  ↻ 3d 4h",
        ])

    def test_one_row_has_even_spacing(self):
        window = {"used_percentage": 8, "resets_at": NOW + 9480}
        data = session(context_window={"used_percentage": 20},
                       rate_limits={"five_hour": window, "seven_day": window})
        row = plain(data, 150)[1]
        self.assertNotIn("   ", row)
        self.assertEqual(row.count("  │  "), 2)

    def test_80_columns(self):
        self.assertEqual(plain(session(), 80), [
            self.top,
            "Context ━━━━──────  42% │ 5-hour  ━━────────  24% │ Week    ━━━━──────  41%",
            "58% left                │ 76% left  ↻ 2h 10m      │ 59% left  ↻ 3d 4h",
        ])

    def test_narrow(self):
        self.assertEqual(plain(session(), 78)[1:], [
            "Context ━━━━──────  42%  58% left",
            "5-hour  ━━────────  24%  76% left   ↻ 2h 10m",
            "Week    ━━━━──────  41%  59% left   ↻ 3d 4h",
        ])

    def test_columns_do_not_move_when_numbers_change(self):
        def starts(columns, used, seconds):
            window = {"used_percentage": used, "resets_at": NOW + seconds}
            data = session(context_window={"used_percentage": used},
                           rate_limits={"five_hour": window, "seven_day": window})
            rows = plain(data, columns)[1:]
            return len(rows), [rows[0].find(x) for x in ("Context", "5-hour", "Week")]

        for columns in (60, 80):
            seen = {str(starts(columns, used, seconds))
                    for used in (None, 0, 5, 42, 100) for seconds in (-1, 59, 86_399, 604_799)}
            self.assertEqual(len(seen), 1, (columns, seen))

    def test_rows_fit_and_nothing_is_dropped_at_every_width(self):
        for used in (0, 100):
            window = {"used_percentage": used, "resets_at": NOW + 86_399}
            data = session(context_window={"used_percentage": used},
                           rate_limits={"five_hour": window, "seven_day": window})
            for columns in range(49, 260):
                rows = plain(data, columns)
                for row in rows:
                    self.assertLessEqual(len(row), columns - s.MARGIN, (columns, row))
                shown = "\n".join(rows)
                for item in ("Opus 5.6 · high effort", "≈$1.84", "42m", "v2.1.357",
                             "Context", "5-hour", "Week"):
                    self.assertIn(item, shown, columns)
                self.assertEqual(shown.count(f"{100 - used}% left"), 3)
                self.assertEqual(shown.count("↻ 23h 59m"), 2)

    def test_every_bar_is_the_same_size(self):
        for columns in (50, 80, 200):
            bars = re.findall("[━─]+", "\n".join(plain(session(), columns)))
            self.assertEqual([len(b) for b in bars], [s.BAR] * 3)


def meters(data):
    """Each meter's text, by label, from the one-per-row layout."""
    rows = plain(data, 60)[-3:]
    return {row.split()[0]: row[s.LABEL + 1:] for row in rows}


class Values(unittest.TestCase):
    def assertUnknown(self, shown):
        self.assertRegex(shown, "^─+ +–  no data yet$")

    def test_first_run_shows_unknown_not_zero(self):
        shown = meters(session(context_window={"used_percentage": None}, rate_limits=None))
        self.assertEqual(list(shown), ["Context", "5-hour", "Week"])
        for value in shown.values():
            self.assertUnknown(value)

    def test_one_missing_limit_leaves_the_other(self):
        shown = meters(session(rate_limits={"seven_day": {"used_percentage": 41}}))
        self.assertUnknown(shown["5-hour"])
        self.assertIn("41%", shown["Week"])

    def test_window_already_reset_is_unknown(self):
        old = {"used_percentage": 88, "resets_at": NOW - 1}
        self.assertUnknown(meters(session(rate_limits={"five_hour": old}))["5-hour"])

    def test_bad_values_blank_only_their_own_item(self):
        for bad in ("50", True, -1, [], {}, float("nan"), float("inf"), 10**400):
            shown = meters(session(context_window={"used_percentage": bad}))
            self.assertUnknown(shown["Context"])
            self.assertIn("24%", shown["5-hour"])

    def test_wrong_shapes_do_not_crash(self):
        for data in (None, [], "x", 3, {}, {"model": 1, "cost": [], "rate_limits": "no"}):
            self.assertTrue(plain(data)[0].startswith("Claude"))

    def test_control_characters_are_removed(self):
        row = plain(session(model={"display_name": "Op\nus\033"}))[0]
        self.assertTrue(row.startswith("Opus · "))

    def test_over_100_is_capped(self):
        row = meters(session(context_window={"used_percentage": 130}))["Context"]
        self.assertIn("100%  0% left", row)

    def test_colour_thresholds(self):
        for used, colour in ((69, s.GREEN), (70, s.YELLOW), (89, s.YELLOW), (90, s.RED)):
            self.assertEqual(s.bar(used)[0][1], colour, used)

    def test_bar_ends(self):
        for used, filled in ((None, 0), (0, 0), (1, 1), (21, 2), (29, 3), (50, 5), (99, 9), (100, 10)):
            self.assertEqual(sum(p.count("━") for p, _ in s.bar(used)), filled, used)

    def test_duration(self):
        for seconds, shown in ((0, "<1m"), (60, "1m"), (3600, "1h 0m"), (90_000, "1d 1h")):
            self.assertEqual(s.duration(seconds), shown)


class Script(unittest.TestCase):
    def run_script(self, stdin, *args, columns="80"):
        # LC_ALL=C: output must be UTF-8 whatever the locale.
        env = {**os.environ, "COLUMNS": columns, "LC_ALL": "C", "PYTHONUTF8": "0"}
        return subprocess.run([sys.executable, ROOT / "statusline.py", *args],
                              input=stdin, capture_output=True, env=env)

    def test_reads_stdin(self):
        for columns in ("80", "", "abc", "0"):
            done = self.run_script(json.dumps(session()).encode(), columns=columns)
            self.assertEqual((done.returncode, done.stderr), (0, b""))
            self.assertIn("42%", done.stdout.decode())

    def test_demo(self):
        done = self.run_script(b"", "--demo")
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertEqual(len(done.stdout.decode().splitlines()), 3)

    def test_unreadable_input_says_so(self):
        for stdin in (b"", b"{oops", b"\xff\xfe\xfa"):
            done = self.run_script(stdin)
            self.assertEqual(done.returncode, 0)
            self.assertIn(b"could not read", done.stdout)
            self.assertIn(b"unreadable input", done.stderr)


class Docs(unittest.TestCase):
    def test_links_resolve(self):
        for page in (ROOT / "README.md", *(ROOT / "docs").glob("*.md")):
            for link in re.findall(r"\]\(([^)#]+)", page.read_text()):
                if not link.startswith("http"):
                    self.assertTrue((page.parent / link).exists(), f"{page.name}: {link}")

    def test_settings_are_documented(self):
        setup = (ROOT / "docs/setup.md").read_text()
        for name in ("WARN_AT", "CRIT_AT", "BAR", "MARGIN"):
            value = getattr(s, name)
            self.assertIn(f"`{name}` (default `{value}`)", setup)


if __name__ == "__main__":
    unittest.main()
