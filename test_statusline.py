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
    def test_everything_on_one_row_when_it_fits(self):
        self.assertEqual(plain(session(), 190), [
            "Opus 5.6 · high effort   ≈$1.84 this session   42m   v2.1.357"
            "   Context ███░░░░░ 42% used 58% left   5-hour █░░░░░░░ 24% used 76% left ↻ 2h 10m"
            "   Week ███░░░░░ 41% used 59% left ↻ 3d 4h",
        ])

    def test_80_columns(self):
        self.assertEqual(plain(session(), 80), [
            "Opus 5.6 · high effort   ≈$1.84 this session   42m   v2.1.357",
            "Context ██░░░░ 42% used 58% left   5-hour █░░░░░ 24% used 76% left ↻ 2h 10m",
            "Week ██░░░░ 41% used 59% left ↻ 3d 4h",
        ])

    def test_rows_fit_and_nothing_is_dropped_at_every_width(self):
        five = {"used_percentage": 100, "resets_at": NOW + 5 * 3600 - 1}
        week = {"used_percentage": 100, "resets_at": NOW + 7 * 86400 - 1}
        data = session(context_window={"used_percentage": 100},
                       rate_limits={"five_hour": five, "seven_day": week})
        for columns in range(45, 260):
            rows = plain(data, columns)
            for row in rows:
                self.assertLessEqual(len(row), columns - s.MARGIN, (columns, row))
            for item in ("Opus 5.6 · high effort", "≈$1.84", "42m", "v2.1.357",
                         "Context", "5-hour", "↻ 4h 59m", "Week", "↻ 6d 23h"):
                self.assertIn(item, "\n".join(rows), columns)

    def test_wider_never_needs_more_rows(self):
        counts = [len(plain(session(), c)) for c in range(45, 260)]
        self.assertEqual(counts, sorted(counts, reverse=True))


def meters(data):
    """Each meter's text, by label, wherever the layout put it."""
    found = re.findall(r"(Context|5-hour|Week) ([█░]+ .*?)(?=   |$)", plain(data, 300)[0])
    return dict(found)


class Values(unittest.TestCase):
    def assertUnknown(self, shown):
        self.assertRegex(shown, "^░+ –$")

    def test_first_run_shows_unknown_not_zero(self):
        shown = meters(session(context_window={"used_percentage": None}, rate_limits=None))
        self.assertEqual(list(shown), ["Context", "5-hour", "Week"])
        for value in shown.values():
            self.assertUnknown(value)

    def test_one_missing_limit_leaves_the_other(self):
        shown = meters(session(rate_limits={"seven_day": {"used_percentage": 41}}))
        self.assertUnknown(shown["5-hour"])
        self.assertIn("41% used", shown["Week"])

    def test_window_already_reset_is_unknown(self):
        old = {"used_percentage": 88, "resets_at": NOW - 1}
        self.assertUnknown(meters(session(rate_limits={"five_hour": old}))["5-hour"])

    def test_bad_values_blank_only_their_own_item(self):
        for bad in ("50", True, -1, [], {}, float("nan"), float("inf"), 10**400):
            shown = meters(session(context_window={"used_percentage": bad}))
            self.assertUnknown(shown["Context"])
            self.assertIn("24% used", shown["5-hour"])

    def test_wrong_shapes_do_not_crash(self):
        for data in (None, [], "x", 3, {}, {"model": 1, "cost": [], "rate_limits": "no"}):
            self.assertTrue(plain(data)[0].startswith("Claude   Context"))

    def test_control_characters_are_removed(self):
        row = plain(session(model={"display_name": "Op\nus\033"}))[0]
        self.assertTrue(row.startswith("Opus · "))

    def test_over_100_is_capped(self):
        row = meters(session(context_window={"used_percentage": 130}))["Context"]
        self.assertIn("100% used 0% left", row)

    def test_colour_thresholds(self):
        for used, colour in ((69, s.GREEN), (70, s.YELLOW), (89, s.YELLOW), (90, s.RED)):
            self.assertEqual(s.bar(used, 10)[0][1], colour, used)

    def test_bar_ends(self):
        for used, filled in ((None, 0), (0, 0), (1, 1), (50, 5), (99, 9), (100, 10)):
            self.assertEqual(len(s.bar(used, 10)[0][0]), filled, used)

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
            self.assertIn("42% used", done.stdout.decode())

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
        for name in ("WARN_AT", "CRIT_AT", "MIN_BAR", "MAX_BAR", "MARGIN"):
            value = getattr(s, name)
            self.assertIn(f"`{name}` (default `{value}`)", setup)


if __name__ == "__main__":
    unittest.main()
