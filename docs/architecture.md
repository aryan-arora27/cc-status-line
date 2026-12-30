# Architecture

```mermaid
flowchart LR
    A[Claude Code] -->|session JSON on stdin| B[statusline.py]
    B <-->|branch and changes| D[git]
    B -->|2 or more coloured rows| C[Below the prompt]
```

Claude Code runs the script after each reply and every 30 seconds. The script reads the JSON, prints the rows and
exits. It keeps no state, makes no network calls and reads no credentials.
Settings come from an optional `config.json` beside the script. `install.py` is separate: it only edits Claude Code's
settings, and never runs after that.
Field reference: <https://code.claude.com/docs/en/statusline>.

## What each item means

- **Context** is `context_window.used_percentage`. With auto-compact on, 100% is the auto-compact window, not the
  model's full context window.
- **Tokens used** adds up the input and cache counts in `context_window.current_usage`, from the last reply.
  **Tokens left** counts down to the same 100%. Compaction can start a little before it reaches 0.
- **5-hour** and **Week** are `rate_limits.five_hour` and `rate_limits.seven_day`. Claude Code sends them only for
  Claude subscriptions, after the first reply. If a reply has come without them, the meters are left out.
- **Spend** is `rate_limits.spend_limit`, which only some organisations' gateways send.
- **Directory** is the last part of `workspace.current_dir`, or `~` for your home folder. It follows Claude if it moves
  to another folder.
- **Branch** comes from running `git` in that directory, because Claude Code sends no current branch. With no branch
  checked out it shows `commit` and the short id instead. Outside a git repository it is left out.
- **Changed** counts files with uncommitted changes in the whole repository, including new files git doesn't ignore. A new
  folder counts as one. It is hidden at zero.
- **Cost** is an estimate at list price, not a bill, so it has a `≈`. It resets on `/clear`.
- **Cache** says whether the prompt cache is still warm, and for how long. Once it is `cold`, the next message has to
  cache the context again, which uses more of the limits. It is hidden if caching is off or not reported.
- **Session name** (in quotes) is the one set with `--name` or `/rename`, otherwise the title Claude Code generates. It is
  left out until there is one, and comes last because its length varies most.

## Advice row

Shown at the bottom only when a rule matches. The first match wins:

1. Context at 90% or more: run `/compact` now.
2. Cache cold with at least 50,000 tokens to re-cache: start fresh with `/clear` if you are moving to a new task.
3. Context at 70% or more: run `/compact` soon, or `/clear` for a new task.

The thresholds are judgement calls, not official figures, and [can be changed](configuration.md). The script can't tell whether your task is finished, so it
words `/clear` as a choice. It never runs a command itself.

## Decisions

- **One meaning per colour.** Green, yellow, orange and red mean how much is used or spent. Effort has its own scale:
  green, blue, purple, orchid, hot pink. Cyan is the model. Every other field has its own bright colour, and a meter's
  text shares its label's colour.
- **Readable colours, with a theme for each background.** In the dark theme, tests hold field colours to a contrast of at
  least 7:1 on four dark backgrounds, and effort colours to 4:1. In the light theme, every colour has at least 4:1 on
  white. Soft warm shades and faint text were tried and were hard to read. The script can't see the terminal's
  background, so you choose the theme.
- **`config.json`, not edits to the script,** so that `git pull` never conflicts with your choices.
- **The installer saves the full path of Python.** A plain `python3` can mean another version inside a virtual
  environment or a project with its own Python. The cost is reinstalling if that Python is removed.
- **The installer never replaces another status line unless told to,** and stops on settings it can't read.
- **Session facts on top, meters below.** All bars are identical. In the grid and one-per-row layouts, fixed widths
  keep columns still as the numbers change. With all meters on one row, items are evenly spaced instead, because fixed
  widths left a hole after Context, which has no reset time. Dividers line up down the meter rows, so each
  meter reads as one block. The number beside a bar is the percent used.
- **Use the width before adding rows.** With three meters, they share one row from 145 columns. From 79, they take
  two, with "left" and the reset time under each bar. Below that, each meter gets its own row. Bars that stretched to fill the
  row were tried and rejected, because their lengths couldn't be compared.
- **Tokens left is worked out, because Claude Code doesn't send the auto-compact window's size.** The tokens and the
  whole-number percentage give a range of possible sizes. If the range holds one likely size (the model's limit or a
  multiple of 100k), that is used. If it holds several, which happens only below 10%, the percent left is shown
  instead of a guess. If it holds none, the size is an estimate, within 10% once context is at 10% and closer as
  it fills. Counting down to the model's full limit was rejected: it could promise 800k when compaction is 200k away.
- **Unknown is `–` with "no data yet", never 0%.** A false 0% would look like a full budget.
- **A limit whose reset time has passed is unknown,** because the old figure no longer applies.
- **A bar is empty only at 0% and full only at 100%.** In between it shows the nearest step.
- **Solid bars on a grey track.** The last block fills in eighths, so a bar has 80 steps in 10 characters. The first
  design, a thin line with 10 steps, was harder to read. It remains when meters are stacked one per row, where solid
  bars would touch.
- **Python, not Bash with `jq`:** easier to test, and checking field types is simpler.
- **`git` runs without optional locks or fsmonitor.** A refresh can't block a git command you are running, and a
  repository's `core.fsmonitor` setting can't make the status line start a program.
- **No session time, version or full path.** They were shown at first, then removed to keep the top row short.

## When something fails

- A missing or malformed field blanks only its own item.
- If `git` is missing, fails or takes over a second, only the branch or the count is left out.
- A bad setting in `config.json` is reported on stderr and its default is used.
- Unreadable input prints a short message in place of the rows, with the reason on stderr.

## Known limits

- Numbers are as of the last reply, so usage from another session appears only after this one's next reply.
- Windows is supported only through WSL.
- Below 49 columns, rows can be wider than the terminal.
- Two folders with the same name look alike, because only the last part of the path is shown.
- A branch switched or file changed while you are idle shows at the next refresh, up to 30 seconds later.
