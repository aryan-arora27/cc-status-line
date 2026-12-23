import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent


class Install(unittest.TestCase):
    """Runs the real installer on a copy of the project, with a made-up home folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        self.home = base / "home"
        self.home.mkdir()
        self.clone = base / "it's a clone"  # awkward to quote, on purpose
        self.clone.mkdir()
        for name in ("install.py", "statusline.py"):
            shutil.copy(ROOT / name, self.clone)
        self.file = self.home / ".claude/settings.json"
        self.env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
        self.env["HOME"] = str(self.home)

    def run_installer(self, *args, ok=True):
        done = subprocess.run([sys.executable, self.clone / "install.py", *args], cwd=self.home,
                              env=self.env, capture_output=True, encoding="utf-8")
        self.assertEqual(done.returncode == 0, ok, done.stdout + done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        return done.stdout + done.stderr

    def write(self, content):
        self.file.parent.mkdir(exist_ok=True)
        self.file.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")

    def settings(self):
        return json.loads(self.file.read_text(encoding="utf-8"))

    def backups(self):
        return list(self.file.parent.glob("*.bak"))

    def test_new_user_gets_a_working_status_line(self):
        self.run_installer()
        entry = self.settings()["statusLine"]
        self.assertEqual((entry["type"], entry["refreshInterval"]), ("command", 30))
        done = subprocess.run(["sh", "-c", entry["command"]], cwd="/", capture_output=True,
                              input=b'{"model": {"display_name": "Some Model"}}',
                              env={"HOME": str(self.home), "PATH": "/usr/bin:/bin", "COLUMNS": "80"})
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertIn(b"Some Model", done.stdout)

    def test_other_settings_are_kept_and_backed_up(self):
        before = {"model": "x", "env": {"NAME": "größe"}, "hooks": {}}
        self.write(before)
        self.file.chmod(0o640)
        self.run_installer()
        after = self.settings()
        self.assertEqual(list(after), ["model", "env", "hooks", "statusLine"])
        self.assertEqual({k: after[k] for k in before}, before)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o640)
        self.assertEqual([json.loads(b.read_text(encoding="utf-8")) for b in self.backups()], [before])

    def test_running_twice_changes_nothing(self):
        self.run_installer()
        before = self.file.read_bytes()
        self.assertIn("Already on", self.run_installer())
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(self.backups(), [])

    def test_own_options_survive_a_reinstall(self):
        self.run_installer()
        settings = self.settings()
        settings["statusLine"].update(padding=2, refreshInterval=5)
        self.write(settings)
        self.run_installer()
        self.assertEqual(self.settings(), settings)

    def test_another_status_line_is_replaced_only_when_asked(self):
        other = {"statusLine": {"type": "command", "command": "other.sh"}}
        self.write(other)
        self.assertIn("--replace", self.run_installer(ok=False))
        self.assertIn("left alone", self.run_installer("--uninstall", ok=False))
        self.assertEqual(self.settings(), other)
        self.run_installer("--replace")
        self.assertIn("statusline.py", self.settings()["statusLine"]["command"])
        self.assertEqual(len(self.backups()), 1)

    def test_broken_settings_are_not_touched(self):
        for content in ('{"model": "x",}', "[1]", '"text"'):
            self.write(content)
            for args in ((), ("--uninstall",), ("--replace",)):
                self.assertIn("Nothing was changed", self.run_installer(*args, ok=False))
                self.assertEqual(self.file.read_text(encoding="utf-8"), content)

    def test_empty_settings_file(self):
        self.write("")
        self.run_installer()
        self.assertEqual(list(self.settings()), ["statusLine"])

    def test_uninstall(self):
        self.write({"model": "x"})
        self.run_installer()
        self.run_installer("--uninstall")
        self.assertEqual(self.settings(), {"model": "x"})
        self.assertIn("No status line", self.run_installer("--uninstall"))

    def test_theme_is_saved_beside_other_choices(self):
        config = self.clone / "config.json"
        config.write_text('{"warn_at": 60}', encoding="utf-8")
        self.run_installer("--theme", "light")
        self.assertEqual(json.loads(config.read_text(encoding="utf-8")), {"warn_at": 60, "theme": "light"})

    def test_a_script_that_fails_is_not_installed(self):
        (self.clone / "statusline.py").write_text("raise SystemExit(1)", encoding="utf-8")
        self.write({"model": "x"})
        self.assertIn("Nothing was changed", self.run_installer(ok=False))
        self.assertEqual(self.settings(), {"model": "x"})

    def test_custom_config_folder_and_symlink(self):
        real = self.home / "dotfiles.json"
        real.write_text("{}", encoding="utf-8")
        custom = self.home / "custom"
        custom.mkdir()
        (custom / "settings.json").symlink_to(real)
        self.env["CLAUDE_CONFIG_DIR"] = str(custom)
        self.run_installer()
        self.assertTrue((custom / "settings.json").is_symlink())
        self.assertIn("statusLine", json.loads(real.read_text(encoding="utf-8")))
        self.assertFalse(self.file.exists())


if __name__ == "__main__":
    unittest.main()
