# Claude Code status line

[![Tests](https://github.com/aryan-arora27/cc-status-line/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/aryan-arora27/cc-status-line/actions/workflows/tests.yml)

A clean, colourful status line for [Claude Code](https://code.claude.com/docs/en/overview). It shows your model, git
branch, cost, context and usage limits below the prompt, and suggests when to compact or start fresh.

![The status line in three states: normal, context filling up, and context nearly full](docs/preview-dark.png)

It is one Python file with no dependencies. It works with any Claude Code plan, on Linux and macOS, and on Windows
through WSL.

## Quick start

You need Claude Code and Python 3.8 or later. `git` is needed for the branch and changes.

```bash
git clone https://github.com/aryan-arora27/cc-status-line.git
cd cc-status-line
python3 install.py
```

The installer shows a preview, backs up your Claude Code settings and turns the status line on for every session.

**Light terminal background?** Use `python3 install.py --theme light` instead.

**Just want to look first?** `python3 statusline.py --demo` prints a preview and changes nothing.

## What it shows

- **Model and effort**, with a colour for each effort level.
- **Folder, branch and uncommitted changes.**
- **`≈$1.84`**: estimated cost of the session at list price. This is not your bill.
- **`cache warm 52m`**: how long until the prompt cache expires. Once it is cold, your next message costs more.
- **Session name**, when there is one.
- **Context**: how full it is, with the tokens used and left (`135k used, 265k left`). By default, 100% is Claude
  Code's auto-compact window, which can be smaller than the model's full limit.
- **5-hour and Week**: your subscription's usage limits, with the time until each resets (`↻`).
- **A suggestion** to run `/compact` or `/clear`, only when it would help.

Bars go from green to yellow at 70% and red at 90%. The layout adapts to the width of your terminal.

### What you see depends on your plan

- **Claude subscription:** everything above. The limits appear after the first reply in a session.
- **API key, Amazon Bedrock, Google Vertex AI and others:** everything except the 5-hour and Week meters, because
  Claude Code has no such limits to report.
- **An organisation with a spend limit:** a Spend meter, if your organisation's gateway reports one.

## Change, update or remove it

```bash
git pull                         # update
python3 install.py --uninstall   # turn it off
```

Keep the folder where it is, because Claude Code runs the script from there. If you move it, see
[Setup](docs/setup.md#move-the-folder). To change colours or thresholds, see [Configuration](docs/configuration.md).

## Privacy

The script makes no network calls, reads no credentials and stores nothing. It uses only the data Claude Code gives
it and the output of `git` in your current folder.

## More

[Setup](docs/setup.md) · [Configuration](docs/configuration.md) · [Troubleshooting](docs/troubleshooting.md) ·
[How it works](docs/architecture.md) · [Testing](docs/testing.md) · [MIT licence](LICENSE)

This is an unofficial project and is not affiliated with Anthropic.
