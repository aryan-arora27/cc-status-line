# Troubleshooting

First run the script by hand from the folder you cloned: `COLUMNS=80 python3 statusline.py --demo`. If that prints five
rows, the script is fine and the cause is in Claude Code's settings.

- **Nothing shows.** Run `python3 install.py` again, which checks that the script runs. Then check that you accepted
  Claude Code's trust prompt for the folder, that `disableAllHooks` isn't `true` in your settings, and that the project
  has no `statusLine` of its own in `.claude/`. Restart sessions that were already open. `claude --debug` logs the script's errors.
- **It stopped after you moved the folder or updated Python.** Run `python3 install.py --replace`.
- **"You already have a status line".** Run `python3 install.py --replace` to use this one instead.
- **Limits show `–`.** Normal before the first reply, and just after a limit resets.
- **There are no 5-hour and Week meters.** Claude Code reports those limits only for Claude subscriptions, not for API
  keys or cloud providers.
- **A setting has no effect.** Run `python3 statusline.py --demo`, which reports mistakes in `config.json`.
- **Context shows `–`.** Normal before the first reply and right after `/compact`.
- **No branch shows.** The directory isn't in a git repository, or `git -C <directory> branch --show-current` fails.
- **Text is hard to read.** On a light background, run `python3 install.py --theme light`.
- **Colours look wrong or are missing.** The terminal needs 256-colour support: `tput colors` should print 256 or more.
- **The branch shows but never a count.** `git status --porcelain` takes over a second there, or there are no changes.
- **Bars change to thin lines.** The window is narrow (under 79 columns for three meters), so the meters are stacked one per
  row.
- **"could not read Claude Code's data".** The input wasn't valid JSON. `claude --debug` shows the reason.
- **Context shows `98% left` instead of tokens left.** Early in a session it is too soon to work out the window's size.
- **Tokens left is lower than the model's limit.** It counts down to the auto-compact window, which `/autocompact` sets.
- **Context differs from `/context`.** That command also estimates messages sent since the last reply.
- **It disappears for a moment.** Claude Code hides it during permission prompts and the help menu.
