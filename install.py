#!/usr/bin/env python3
"""Turn this status line on or off in Claude Code's user settings.

    python3 install.py                  turn it on
    python3 install.py --theme light    turn it on, for a light terminal background
    python3 install.py --uninstall      turn it off

Only the "statusLine" entry of settings.json changes, and the file is backed up first.
"""
import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
SCRIPT = FOLDER / "statusline.py"
CONFIG = FOLDER / "config.json"
REFRESH_SECONDS = 30


def settings_file():
    folder = os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
    # Resolved, so that a symlink into a dotfiles folder is kept.
    return (Path(folder).expanduser() / "settings.json").resolve()


def read_object(file):
    """The JSON object in a file, or {} if there is no file. Stops on anything else."""
    try:
        content = file.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        sys.exit(f"Could not read {file}: {error}\nNothing was changed.")
    try:
        data = json.loads(content) if content.strip() else {}
    except (ValueError, RecursionError) as error:
        sys.exit(f"{file} is not valid JSON: {error}\nFix it and try again. Nothing was changed.")
    if not isinstance(data, dict):
        sys.exit(f"{file} does not hold a JSON object. Nothing was changed.")
    return data


def write_object(file, data):
    """Replace the file in one step, so a crash can't leave half of it."""
    file.parent.mkdir(parents=True, exist_ok=True)
    draft = file.with_name(f"{file.name}.{os.getpid()}.tmp")
    try:
        draft.touch(mode=0o600)
        draft.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if file.exists():
            shutil.copymode(file, draft)
        os.replace(draft, file)
    finally:
        if draft.exists():
            draft.unlink()


def back_up(file):
    """Copy the file beside itself, never over an earlier backup."""
    if not file.exists():
        return
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = file.with_name(f"{file.name}.{stamp}.bak")
    count = 1
    while backup.exists():
        count += 1
        backup = file.with_name(f"{file.name}.{stamp}-{count}.bak")
    shutil.copy2(file, backup)
    print(f"Backed up your settings to {backup}")


def command():
    # The full path of the real Python, because "python3" can mean something else in
    # another folder or virtual environment.
    python = getattr(sys, "_base_executable", None) or sys.executable
    return f"{shlex.quote(python)} {shlex.quote(str(SCRIPT))}"


def is_ours(entry):
    """Whether a statusLine entry runs this copy of the script."""
    try:
        return str(SCRIPT) in shlex.split(entry["command"])
    except (TypeError, KeyError, ValueError, AttributeError):
        return False


def check_it_runs():
    columns = str(shutil.get_terminal_size().columns)
    done = subprocess.run(["sh", "-c", command() + " --demo"], stdout=subprocess.PIPE,
                          env={**os.environ, "COLUMNS": columns})
    if done.returncode or not done.stdout:
        sys.exit("The status line did not run (see above). Nothing was changed.")
    print("Preview, with sample data:\n", flush=True)
    sys.stdout.buffer.write(done.stdout + b"\n")
    sys.stdout.flush()


def install(theme, replace):
    file = settings_file()
    settings = read_object(file)
    config = read_object(CONFIG) if theme else None
    current = settings.get("statusLine")
    if current and not is_ours(current) and not replace:
        sys.exit(f"You already have a status line:\n\n  {json.dumps(current, ensure_ascii=False)}\n\n"
                 "Nothing was changed. To use this one instead, run:\n\n  python3 install.py --replace")
    if theme and config.get("theme") != theme:
        write_object(CONFIG, {**config, "theme": theme})
    check_it_runs()

    if is_ours(current):  # keep any options added by hand, such as padding
        entry = {**current, "type": "command", "command": command()}
    else:
        entry = {"type": "command", "command": command(), "refreshInterval": REFRESH_SECONDS}
    if entry == current:
        print(f"Already on in {file}")
    else:
        back_up(file)
        write_object(file, {**settings, "statusLine": entry})
        print(f"Turned on in {file}")
    print("It shows in every Claude Code session. If one is already open and doesn't show it, restart that session.")
    print(f"Keep this folder: Claude Code runs the script from {FOLDER}")
    if settings.get("disableAllHooks"):
        print('Note: your settings have "disableAllHooks" on, which also hides the status line.')
    if not shutil.which("git"):
        print("Note: git was not found, so the branch and changes won't show.")


def uninstall():
    file = settings_file()
    settings = read_object(file)
    current = settings.get("statusLine")
    if not current:
        print(f"No status line is set in {file}")
    elif not is_ours(current):
        sys.exit(f"The status line in {file} isn't this copy, so it was left alone:\n\n"
                 f"  {json.dumps(current, ensure_ascii=False)}")
    else:
        back_up(file)
        del settings["statusLine"]
        write_object(file, settings)
        print(f"Turned off in {file}. You can now delete {FOLDER}")


def main():
    parser = argparse.ArgumentParser(description="Turn this status line on or off in Claude Code.")
    parser.add_argument("--theme", choices=("dark", "light"), help="match your terminal's background (default: dark)")
    parser.add_argument("--replace", action="store_true", help="replace a different status line")
    parser.add_argument("--uninstall", action="store_true", help="turn it off")
    options = parser.parse_args()
    if sys.version_info < (3, 8):
        sys.exit("Python 3.8 or later is needed.")
    if os.name == "nt":
        sys.exit("Windows is only supported through WSL. Run this inside WSL.")
    try:
        if options.uninstall:
            uninstall()
        else:
            install(options.theme, options.replace)
    except OSError as error:
        sys.exit(f"Stopped: {error}")


if __name__ == "__main__":
    main()
