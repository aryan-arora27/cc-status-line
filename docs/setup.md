# Setup

Needs Python 3.8 or later (only tested on 3.12). `git` is optional; without it, no branch is shown. There are no secrets.

## Install

1. Back up your settings: `cp -p ~/.claude/settings.json ~/.claude/settings.json.before-statusline`
2. Add this entry to `~/.claude/settings.json`, with the path to your copy of the script:

```json
"statusLine": {
  "type": "command",
  "command": "python3 /path/to/cc-status-line/statusline.py",
  "refreshInterval": 30
}
```

`refreshInterval` re-runs the script every 30 seconds, which keeps the countdowns current while you are idle.
The entry applies to every project.

## Configure

Edit the constants at the top of `statusline.py`:

- `WARN_AT` (default `70`): percent used at which a bar turns yellow.
- `CRIT_AT` (default `90`): percent used at which a bar turns red.
- `BAR` (default `10`): length of every bar, in characters. Longer bars need a wider terminal for each layout.
- `MAX_NAME` (default `36`): longest directory, branch or session name shown before it is shortened with `…`.
- `MARGIN` (default `4`): columns left free for Claude Code's own spacing.

The script also reads `COLUMNS`, which Claude Code sets to the terminal width. Without it, 80 is assumed.

## Update, move, undo

- **Update:** edits to the script show at the next refresh. Nothing needs restarting.
- **Move:** the settings entry holds the full path, so change it if you move this folder.
- **Undo:** delete the `statusLine` entry. Prefer this to restoring the backup, which would also undo any later
  settings changes.
- **Back up:** the script stores no data, so this git repository is all there is.
