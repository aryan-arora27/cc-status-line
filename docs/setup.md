# Setup

## Requirements

- **Claude Code.** Any plan works. Older versions send less data, so some items may be missing.
- **Python 3.8 or later.** Check with `python3 --version`.
- **`git` 2.22 or later**, only for the branch and changes.
- **A terminal with 256 colours.** Check that `tput colors` prints 256 or more.
- **Linux, macOS, or Windows through WSL.** On WSL, install it inside WSL, where Claude Code runs.

## Install

```bash
git clone https://github.com/aryan-arora27/cc-status-line.git
cd cc-status-line
python3 install.py
```

Clone it somewhere permanent, because Claude Code runs the script from that folder. The installer:

1. Reads your Claude Code settings, and stops without changing anything if the file is damaged or you already have a
   different status line.
2. Runs the script once and shows you a preview.
3. Backs up `settings.json` beside itself, as `settings.json.<date>-<time>.bak`.
4. Adds a `statusLine` entry. Nothing else in the file changes.

It is safe to run again.

- `--theme light` or `--theme dark`: match your terminal's background. The default is dark.
- `--replace`: use this status line instead of a different one you already have. The old entry stays in the backup.
- `--uninstall`: turn it off.

Your settings are in `~/.claude/settings.json`, or in the folder `CLAUDE_CONFIG_DIR` names if you set that.

## Install by hand

Add this to `~/.claude/settings.json`, with the full path to your copy:

```json
"statusLine": {
  "type": "command",
  "command": "python3 /path/to/cc-status-line/statusline.py",
  "refreshInterval": 30
}
```

`refreshInterval` runs the script again every 30 seconds, which keeps the countdowns current while you are idle. To
use the status line in one project only, put the entry in that project's `.claude/settings.local.json` instead.

## Update

Run `git pull` in the folder. Open sessions pick up the new version at the next refresh. Your `config.json` is kept.

## Move the folder

Move it, then run `python3 install.py --replace` in the new place. The old entry points to a file that is gone, so
the installer sees it as a different status line. Do the same after removing the Python version you installed with.

## Remove

Run `python3 install.py --uninstall`, then delete the folder. If you used `--replace`, your earlier status line is in
the oldest `settings.json.*.bak`; copy its `statusLine` entry back. Prefer that to restoring the whole file, which
would also undo any later changes to your settings.

## Back up

The only file worth keeping is `config.json`, if you made one.
