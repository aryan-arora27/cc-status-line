# Architecture

```mermaid
flowchart LR
    A[Claude Code] -->|session JSON on stdin| B[statusline.py]
    B -->|1 or more coloured rows| C[Below the prompt]
```

Claude Code runs the script after each reply and every 30 seconds. The script reads the JSON, prints the rows and
exits. It keeps no state, makes no network calls and reads no credentials.
Field reference: <https://code.claude.com/docs/en/statusline>.

## What each item means

- **Context** is `context_window.used_percentage`. With auto-compact on, 100% is the auto-compact window, not the
  model's full context window.
- **5-hour** and **Week** are `rate_limits.five_hour` and `rate_limits.seven_day`. Claude Code sends them only for
  Claude subscriptions, after the first reply.
- **Cost** is an estimate at list price, not a bill, so it has a `≈`. It resets on `/clear`.
- **Time** is how long the session has been open, including earlier parts of a resumed session.

## Decisions

- **Fill each row before starting another.** Items keep one order and wrap only when the next one doesn't fit, so
  nothing is ever dropped. Bars take the longest length that doesn't add a row. With typical values that is three rows
  at 80 columns and one row from about 180. Fixed two-row and four-row layouts were rejected for wasting width.
- **Unknown is `–`, never 0%.** A false 0% would look like a full budget.
- **A limit whose reset time has passed is unknown,** because the old figure no longer applies.
- **A bar is empty only at 0% and full only at 100%.** In between it rounds down, but shows at least one cell.
- **Python, not Bash with `jq`:** easier to test, and checking field types is simpler.

## When something fails

- A missing or malformed field blanks only its own item.
- Unreadable input prints a short message in place of the rows, with the reason on stderr.

## Known limits

- Numbers are as of the last reply, so usage from another session appears only after this one's next reply.
- Below about 45 columns, rows can be wider than the terminal.
- Width counts each character as one column, which would be wrong for a model name with wide characters.
