# Troubleshooting

First run the script by hand from this folder: `COLUMNS=80 python3 statusline.py --demo`. If that prints five
rows, the script is fine and the cause is in Claude Code's settings.

- **Nothing shows.** Check that the path in `~/.claude/settings.json` is right, that you accepted the trust prompt for
  the folder, and that `disableAllHooks` isn't `true`. `claude --debug` logs the script's errors.
- **Limits show `–`.** Normal before the first reply, and just after a limit resets. If it stays, the session
  probably isn't using a Claude subscription.
- **Context shows `–`.** Normal before the first reply and right after `/compact`.
- **No branch shows.** The directory isn't in a git repository, or `git -C <directory> branch --show-current` fails.
- **Colours look wrong or are missing.** The terminal needs 256-colour support: `tput colors` should print 256 or more.
- **The branch shows but never a count.** `git status --porcelain` takes over a second there, or there are no changes.
- **Bars change to thin lines.** The window is under 79 columns wide, so the meters are stacked one per row.
- **"could not read Claude Code's data".** The input wasn't valid JSON. `claude --debug` shows the reason.
- **Context differs from `/context`.** That command also estimates messages sent since the last reply.
- **It disappears for a moment.** Claude Code hides it during permission prompts and the help menu.
