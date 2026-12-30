import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import statusline as s

ROOT = Path(__file__).parent
NOW = 1_800_000_000


def session(**changes):
    data = {
        "model": {"display_name": "Opus 5.6"},
        "effort": {"level": "high"},
        "session_name": "Fix login bug",
        "prompt_cache": {"warm": True, "caching_observed": True, "expires_at": NOW + 3120},
        "cost": {"total_cost_usd": 1.84},
        "context_window": {"used_percentage": 42},
        "rate_limits": {
            "five_hour": {"used_percentage": 23.5, "resets_at": NOW + 7800},
            "seven_day": {"used_percentage": 41.2, "resets_at": NOW + 273_600},
        },
    }
    data.update(changes)
    return data


def context(tokens, window, model_limit=1_000_000):
    """What Claude Code sends when 100% means `window` tokens."""
    return {"used_percentage": min(100, round(tokens * 100 / window)), "context_window_size": model_limit,
            "current_usage": {"input_tokens": 2, "cache_creation_input_tokens": tokens // 10,
                              "cache_read_input_tokens": tokens - tokens // 10 - 2, "output_tokens": 999}}


def plain(data, columns=80, **place):
    return [re.sub(r"\033\[[\d;]+m", "", r) for r in s.render(data, columns, NOW, **place)]


class Layout(unittest.TestCase):
    def test_facts_order(self):
        self.assertEqual(plain(session(), 300)[0],
                         "Opus 5.6 · high effort  │  ≈$1.84  │  cache warm 52m"
                         "  │  “Fix login bug”")

    def test_facts_wrap_when_the_row_is_full(self):
        self.assertEqual(plain(session(), 70)[:2], [
            "Opus 5.6 · high effort  │  ≈$1.84  │  cache warm 52m",
            "“Fix login bug”",
        ])

    def test_wide(self):
        self.assertEqual(plain(session(context_window=context(84_000, 200_000)), 145)[1:], [
            "Context ████▎      42%  84k used, 116k left  │  "
            "5-hour ██▍        24%  76% left  ↻ 2h 10m  │  "
            "Week ████▏      41%  59% left  ↻ 3d 4h",
        ])

    def test_one_row_has_even_spacing(self):
        window = {"used_percentage": 8, "resets_at": NOW + 9480}
        data = session(context_window={"used_percentage": 20},
                       rate_limits={"five_hour": window, "seven_day": window})
        row = plain(data, 150)[1]
        self.assertNotIn("   ", re.sub("[█▏▎▍▌▋▊▉]+ *", "#", row))
        self.assertEqual(row.count("  │  "), 2)

    def test_80_columns(self):
        self.assertEqual(plain(session(), 80)[1:], [
            "Context ████▎       42% │ 5-hour  ██▍         24% │ Week    ████▏       41%",
            "58% left                │ 76% left  ↻ 2h 10m      │ 59% left  ↻ 3d 4h",
        ])
        self.assertEqual(plain(session(context_window=context(135_000, 400_000)), 80)[2],
                         "135k used, 265k left    │ 76% left  ↻ 2h 10m      │ 59% left  ↻ 3d 4h")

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
            rows = plain(data, columns)
            rows = rows[next(i for i, row in enumerate(rows) if "Context" in row):]
            rows = [row for row in rows if not re.search("→|nearly full", row)]
            return len(rows), [rows[0].find(x) for x in ("Context", "5-hour", "Week")]

        for columns in (60, 80):
            seen = {str(starts(columns, used, seconds))
                    for used in (None, 0, 5, 42, 100) for seconds in (-1, 59, 86_399, 604_799)}
            self.assertEqual(len(seen), 1, (columns, seen))

    def test_rows_fit_and_nothing_is_dropped_at_every_width(self):
        names = ("five_hour", "seven_day", "spend_limit")
        for used, limits in itertools.product((0, 80, 100), (names[:0], names[:2], names[2:], names)):
            window = {"used_percentage": used, "resets_at": NOW + 86_399}
            data = session(context_window={"used_percentage": used}, rate_limits={n: window for n in limits})
            for columns in range(49, 260):
                rows = plain(data, columns)
                for row in rows:
                    self.assertLessEqual(len(row), columns - s.MARGIN, (columns, row))
                shown = "\n".join(rows)
                for item in ("Opus 5.6 · high effort", "≈$1.84", "cache warm 52m", "“Fix login bug”",
                             "Context"):
                    self.assertIn(item, shown, columns)
                self.assertEqual(shown.count(f"{100 - used}% left"), 1 + len(limits))
                self.assertEqual(shown.count("↻ 23h 59m"), len(limits))

    def test_token_amounts_fit_at_every_width(self):
        for used, window in ((135_000, 400_000), (1, 1_000_000), (499_000, 1_000_000), (999_600, 1_000_000)):
            data = session(context_window=context(used, window))
            amounts = s.context_amounts(data)
            self.assertLessEqual(len(amounts), s.AMOUNTS)
            for columns in range(49, 260):
                rows = plain(data, columns)
                self.assertIn(amounts, "\n".join(rows))
                for row in rows:
                    self.assertLessEqual(len(row), columns - s.MARGIN, (columns, row))

    def test_every_bar_is_the_same_size(self):
        for bar in (s.solid_bar, s.thin_bar):
            for used in (None, *range(101)):
                self.assertEqual(s.width(bar(used)), s.BAR, (bar, used))

    def test_solid_bars_unless_stacked(self):
        for columns, solid in ((60, False), (80, True), (200, True)):
            shown = "".join(plain(session(), columns))
            self.assertEqual(("█" in shown, "━" in shown), (solid, not solid), columns)


def meters(data):
    """Each meter's text, by label, as shown one per row."""
    found = {}
    for label, used, seconds, amounts in s.meters(data, NOW):
        row = s.card(label, used, True, s.thin_bar) + [("  ", "")] + s.remaining(label, used, seconds, amounts, True)
        found[label] = "".join(part for part, _ in row)[s.LABEL + 1:]
    return found


class Values(unittest.TestCase):
    def assertUnknown(self, shown):
        self.assertRegex(shown, "^─+ +–  no data yet$")

    def test_first_run_shows_unknown_not_zero(self):
        shown = meters(session(context_window={"used_percentage": None}, prompt_cache=None, rate_limits=None))
        self.assertEqual(list(shown), ["Context", "5-hour", "Week"])
        for value in shown.values():
            self.assertUnknown(value)

    def test_accounts_without_limits_show_only_context(self):
        for limits in (None, {}, "no"):
            self.assertEqual(list(meters(session(rate_limits=limits))), ["Context"])
        # Right after /compact the context is unknown, but it is still known that there are no limits.
        compacted = session(rate_limits=None, context_window={"used_percentage": None})
        self.assertEqual(list(meters(compacted)), ["Context"])

    def test_spend_limit(self):
        spend = {"used_percentage": 62.8, "resets_at": NOW + 86400 * 20}
        shown = meters(session(rate_limits={"spend_limit": spend}))
        self.assertEqual(list(shown), ["Context", "Spend"])
        self.assertIn("63%  37% left   ↻ 20d 0h", shown["Spend"])
        self.assertEqual(list(meters(session(rate_limits={**session()["rate_limits"], "spend_limit": spend}))),
                         ["Context", "5-hour", "Week", "Spend"])

    def test_one_missing_limit_leaves_the_other(self):
        shown = meters(session(rate_limits={"seven_day": {"used_percentage": 41}}))
        self.assertUnknown(shown["5-hour"])
        self.assertIn("41%", shown["Week"])

    def test_window_already_reset_is_unknown(self):
        old = {"used_percentage": 88, "resets_at": NOW - 1}
        self.assertUnknown(meters(session(rate_limits={"five_hour": old}))["5-hour"])

    def test_context_amounts(self):
        def shown(*args):
            return s.context_amounts({"context_window": context(*args)})

        # Real figures from a session whose auto-compact window is 400k in a 1M model.
        self.assertEqual(shown(135_075, 400_000), "135k used, 265k left")
        self.assertEqual(shown(200_666, 400_000), "201k used, 199k left")
        self.assertEqual(shown(15_500, 200_000, 200_000), "16k used, 184k left")
        self.assertEqual(shown(250_000, 1_000_000), "250k used, 750k left")
        self.assertEqual(shown(410_000, 400_000), "410k used, 0 left")
        # Too early to tell 400k from 500k: say what is known.
        self.assertEqual(shown(8_000, 400_000), "8k used, 98% left")
        self.assertEqual(shown(500, 400_000), "500 used, 100% left")

    def test_context_left_is_close_for_any_window(self):
        for model_limit in (200_000, 1_000_000):
            for window in range(100_000, model_limit + 1, 10_000):
                for tokens in range(1_000, window, 7_000):
                    sent = context(tokens, window, model_limit)
                    if sent["used_percentage"] == 100:
                        continue
                    size = s.context_limit(tokens, sent["used_percentage"], model_limit)
                    if size is None:
                        self.assertLess(sent["used_percentage"], 10, (window, tokens))
                    elif sent["used_percentage"] >= 10:
                        self.assertLess(abs(size - window) / window, 0.1, (window, tokens))
                    if size is not None and window in (200_000, 400_000, 1_000_000):
                        self.assertEqual(size, window, tokens)

    def test_no_amounts_without_trustworthy_tokens(self):
        good = context(84_000, 200_000)
        for change in ({"current_usage": None}, {"current_usage": {"input_tokens": 0}}, {"current_usage": "x"},
                       {"current_usage": {"input_tokens": float("nan")}}, {"context_window_size": None},
                       {"current_usage": {"input_tokens": 2_000_000}}):
            self.assertIn("42%  58% left", meters(session(context_window={**good, **change}))["Context"], change)

    def test_bad_values_blank_only_their_own_item(self):
        for bad in ("50", True, -1, [], {}, float("nan"), float("inf"), 10**400):
            shown = meters(session(context_window={"used_percentage": bad}))
            self.assertUnknown(shown["Context"])
            self.assertIn("24%", shown["5-hour"])

    def test_wrong_shapes_do_not_crash(self):
        for data in (None, [], "x", 3, {}, {"model": 1, "cost": [], "rate_limits": "no"}):
            self.assertTrue(plain(data)[0].startswith("Claude"))

    def test_cost_colour_rises(self):
        for cost, colour in ((0, "green"), (4.99, "green"), (5, "yellow"), (10, "orange"), (20, "red"), (999, "red")):
            self.assertEqual(s.cost_colour(cost), s.COLOURS[colour], cost)

    def test_each_effort_has_its_own_colour(self):
        for level in ("low", "medium", "high", "xhigh", "max", "brand-new"):
            colour = s.COLOURS.get(f"{level} effort", s.COLOURS["other effort"])
            row = s.render(session(effort={"level": level}), 300, NOW)[0]
            self.assertIn(f"{colour}{level} effort", row)

    def test_themes(self):
        self.assertEqual(*(set(theme) for theme in s.THEMES.values()))
        for name, theme in s.THEMES.items():
            self.assertEqual(len(set(theme.values())), len(theme), f"{name}: two fields share a colour")

    def test_colours_are_readable(self):
        def luminance(rgb):
            parts = [c / 255 for c in rgb]
            parts = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
            return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

        def rgb(style):
            code = int(re.search(r"38;5;(\d+)m", style)[1])
            if code >= 232:
                return [8 + 10 * (code - 232)] * 3
            code -= 16
            return [55 + 40 * c if c else 0 for c in (code // 36, code // 6 % 6, code % 6)]

        # Ubuntu's purple, GNOME's dark default, plain dark grey and black; then white and near-white.
        backgrounds = {
            "dark": ((0x30, 0x0A, 0x24), (0x17, 0x14, 0x21), (0x1E, 0x1E, 0x1E), (0, 0, 0)),
            "light": ((255, 255, 255), (0xFA, 0xFA, 0xFA)),
        }
        for name, theme in s.THEMES.items():
            for background in backgrounds[name]:
                for field, style in theme.items():
                    if "38;5;" not in style:  # the bar track, and cyan, which the terminal defines
                        continue
                    light, dark = sorted((luminance(rgb(style)), luminance(background)), reverse=True)
                    soft = name == "light" or "effort" in field or field == "lines"
                    self.assertGreaterEqual((light + 0.05) / (dark + 0.05),
                                            4 if soft else 7, (name, field, background))

    def test_all_text_is_coloured(self):
        for used in (42, 75, 95):
            data = session(cwd="/srv/app", context_window={"used_percentage": used})
            for columns in (60, 80, 300):
                for row in s.render(data, columns, NOW, git=("main", 3)):
                    bare = re.sub(r"(\033\[[\d;]+m)+[^\033]*\033\[0m", "", row.replace(s.BOLD + "\033", "\033")
                                  )
                    self.assertEqual(bare.strip(), "", row)

    def test_advice(self):
        def shown(used, warm=True, tokens=80_000, **cache):
            cache = {"warm": warm, "recache_tokens_if_cold": tokens, **cache}
            rows = plain(session(context_window={"used_percentage": used}, prompt_cache=cache), 300)
            return next((row for row in rows if "→" in row), None)

        compact_soon = "→ Run /compact soon  │  or /clear for a new task"
        self.assertIsNone(shown(69))
        self.assertEqual(shown(70), compact_soon)
        self.assertEqual(shown(90), "→ Run /compact now  │  context is nearly full")
        fresh = "→ New task? Start fresh with /clear  │  cache is cold, 80k tokens to redo"
        self.assertEqual(shown(20, warm=False), fresh)
        self.assertEqual(shown(20, expires_at=NOW), fresh)
        self.assertEqual(shown(75, warm=False), fresh)
        self.assertIn("/compact now", shown(95, warm=False))
        self.assertIsNone(shown(20, warm=False, tokens=49_999))
        self.assertIsNone(shown(20, warm=False, tokens=None))
        self.assertIsNone(shown(20, warm=False, caching_observed=False))
        self.assertIsNone(shown(None, warm=False))

    def test_cache_states(self):
        def shown(**cache):
            row = "  ".join(plain(session(prompt_cache=cache), 300))
            found = re.search(r"cache .*?(?=  )", row)
            return found and found[0]

        self.assertEqual(shown(warm=True, expires_at=NOW + 240), "cache warm 4m")
        self.assertEqual(shown(warm=True, expires_at=None), "cache warm")
        self.assertEqual(shown(warm=True, expires_at=NOW), "cache cold")
        self.assertEqual(shown(warm=False, expires_at=None), "cache cold")
        self.assertIsNone(shown(warm=False, caching_observed=False))
        self.assertIsNone(shown(warm="yes"))
        self.assertIsNone(shown())

    def test_no_session_name_yet(self):
        self.assertNotIn("“", "".join(plain(session(session_name=None))))

    def test_control_characters_are_removed(self):
        row = plain(session(model={"display_name": "Op\nus\033"}))[0]
        self.assertTrue(row.startswith("Opus · "))

    def test_over_100_is_capped(self):
        row = meters(session(context_window={"used_percentage": 130}))["Context"]
        self.assertIn("100%  0% left", row)

    def test_colour_thresholds(self):
        for used, colour in ((69, "green"), (70, "yellow"), (89, "yellow"), (90, "red")):
            self.assertEqual(s.thin_bar(used)[0][1], s.COLOURS[colour], used)

    def test_bar_ends(self):
        for used, filled in ((None, 0), (0, 0), (1, 1), (21, 2), (29, 3), (50, 5), (99, 9), (100, 10)):
            self.assertEqual(sum(p.count("━") for p, _ in s.thin_bar(used)), filled, used)

    def test_solid_bar_fills_in_eighths(self):
        for used, filled in ((None, ""), (0, ""), (1, "▏"), (21, "██▏"), (24, "██▍"), (29, "██▉"),
                             (50, "█" * 5), (99, "█" * 9 + "▉"), (100, "█" * 10)):
            self.assertEqual(s.paint([(p, "") for p, _ in s.solid_bar(used)]).rstrip(), filled, used)

    def test_duration(self):
        for seconds, shown in ((0, "<1m"), (60, "1m"), (3600, "1h 0m"), (90_000, "1d 1h")):
            self.assertEqual(s.duration(seconds), shown)


class Place(unittest.TestCase):
    def git(self, folder, *args):
        subprocess.run(["git", "-C", folder, "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)

    def test_directory_branch_and_changes_are_shown(self):
        data = session(workspace={"current_dir": "/home/me/app"})
        self.assertTrue(plain(data, 300, git=("main", 3), home="/home/me")[0].startswith(
            "Opus 5.6 · high effort  │  app  │  main · 3 changed  │  ≈$1.84  │  cache"))

    def test_no_count_when_clean_or_unknown(self):
        for changed in (0, None):
            row = plain(session(), 300, git=("main", changed))[0]
            self.assertIn("│  main  │", row)
            self.assertNotIn("changed", row)

    def test_nothing_outside_git(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(s.git_state(folder))
        for bad in (None, "", 3, "/no/such/folder"):
            self.assertIsNone(s.git_state(bad))

    def test_git_states(self):
        with tempfile.TemporaryDirectory() as folder:
            self.git(folder, "init", "-b", "new")
            self.assertEqual(s.git_state(folder), ("new", 0))  # before any commit
            (Path(folder) / "a").write_text("1")
            self.assertEqual(s.git_state(folder), ("new", 1))  # untracked
            self.git(folder, "add", "a")
            self.git(folder, "commit", "-m", "x")
            self.assertEqual(s.git_state(folder), ("new", 0))
            (Path(folder) / "a").write_text("22")  # modified
            (Path(folder) / "b").write_text("1")
            self.git(folder, "checkout", "-b", "feat/größe")
            sub = Path(folder) / "sub"
            sub.mkdir()
            self.assertEqual(s.git_state(str(sub)), ("feat/größe", 2))  # counts the whole repository
            self.git(folder, "checkout", "--detach")
            ref, changed = s.git_state(folder)
            self.assertRegex(ref, "^commit [0-9a-f]{7,}$")
            self.assertEqual(changed, 2)

    def test_slow_status_keeps_the_branch(self):
        real = s.run_git
        s.run_git = lambda folder, *args: None if args[0] == "status" else "main\n"
        try:
            self.assertEqual(s.git_state("/x"), ("main", None))
        finally:
            s.run_git = real

    def test_folder_name(self):
        for path, shown in (("/home/me", "~"), ("/home/me/", "~"), ("/home/me/a", "a"),
                            ("/srv/me/b/", "b"), ("/", "/")):
            self.assertEqual(s.folder_name(path, "/home/me"), shown)

    def test_long_names_fit_and_keep_their_start(self):
        self.assertTrue(s.shorten("feat/" + "x" * 80).startswith("feat/xx"))
        for name in ("x" * 90, "/" + "x" * 90, "項目/" * 30, "項" * 60):
            self.assertLessEqual(s.text_width(s.shorten(name)), s.SETTINGS["max_name"])
            data = session(cwd=name, session_name=name)
            for columns in range(49, 200):
                for row in plain(data, columns, git=(name, 9999)):
                    self.assertLessEqual(s.text_width(row), columns - s.MARGIN)


class Script(unittest.TestCase):
    def setUp(self):
        # A copy, so that your own config.json can't affect the tests.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        shutil.copy(ROOT / "statusline.py", self.folder)

    def run_script(self, stdin, *args, columns="80"):
        # LC_ALL=C: output must be UTF-8 whatever the locale.
        env = {**os.environ, "COLUMNS": columns, "LC_ALL": "C", "PYTHONUTF8": "0"}
        return subprocess.run([sys.executable, self.folder / "statusline.py", *args],
                              input=stdin, capture_output=True, env=env)

    def test_reads_stdin(self):
        for columns in ("80", "", "abc", "0"):
            done = self.run_script(json.dumps(session()).encode(), columns=columns)
            self.assertEqual((done.returncode, done.stderr), (0, b""))
            self.assertIn("42%", done.stdout.decode())

    def test_demo(self):
        done = self.run_script(b"", "--demo")
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertEqual(len(done.stdout.decode().splitlines()), 5)

    def configured(self, config):
        (self.folder / "config.json").write_text(config, encoding="utf-8")
        done = self.run_script(json.dumps(session(context_window={"used_percentage": 60})).encode())
        self.assertEqual(done.returncode, 0)
        return done.stdout.decode(), done.stderr.decode()

    def test_config_changes_settings(self):
        out, err = self.configured('{"theme": "light", "warn_at": 55, "cost_steps": [1, 2, 3]}')
        self.assertEqual(err, "")
        self.assertIn("/compact soon", out)
        light = s.THEMES["light"]
        self.assertIn(light["Context"] + "Context", out)
        self.assertIn(light["yellow"] + "≈$1.84", out)

    def test_bad_config_keeps_defaults_and_says_so(self):
        default, _ = self.configured("{}")
        for config in ("{oops", "[]", '{"theme": "blue"}', '{"theme": []}', '{"warn_at": "x"}', '{"crit_at": true}',
                       '{"cost_steps": [3, 2, 1]}', '{"cost_steps": [1, "a", 2]}', '{"max_name": 1}',
                       '{"max_name": 20.5}', '{"cold_tokens": -1}', '{"typo": 1}'):
            out, err = self.configured(config)
            self.assertEqual(out, default, config)
            self.assertIn("ignoring", err, config)

    def test_unreadable_input_says_so(self):
        for stdin in (b"", b"{oops", b"\xff\xfe\xfa"):
            done = self.run_script(stdin)
            self.assertEqual(done.returncode, 0)
            self.assertIn(b"could not read", done.stdout)
            self.assertIn(b"unreadable input", done.stderr)


class Docs(unittest.TestCase):
    def test_links_resolve(self):
        for page in (ROOT / "README.md", *(ROOT / "docs").glob("*.md")):
            for link in re.findall(r"\]\(([^)#]+)", page.read_text(encoding="utf-8")):
                if not link.startswith("http"):
                    self.assertTrue((page.parent / link).exists(), f"{page.name}: {link}")

    def test_settings_are_documented(self):
        page = (ROOT / "docs/configuration.md").read_text(encoding="utf-8")
        for name, value in s.SETTINGS.items():
            self.assertIn(f"`{name}` (default `{json.dumps(value)}`)", page)
        example = json.loads(re.search(r"```json\n(.*?)```", page, re.S)[1])
        for name, value in example.items():
            self.assertTrue(s.valid(name, value), name)

    def test_installer_options_are_documented(self):
        pages = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "docs").glob("*.md"))
        for option in re.findall(r'add_argument\("(--[a-z]+)"', (ROOT / "install.py").read_text(encoding="utf-8")):
            self.assertIn(option, pages)


if __name__ == "__main__":
    unittest.main()
