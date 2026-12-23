# Configuration

Every setting is optional. To change one, create `config.json` in this folder, next to `statusline.py`, with only the
settings you want to change:

```json
{
  "theme": "light",
  "warn_at": 60,
  "cost_steps": [2, 5, 10]
}
```

Changes show at the next refresh, within 30 seconds. Git ignores this file, so updates don't overwrite it. A value
that isn't valid is ignored and its default is used. Run `python3 statusline.py --demo` to see any such message.

- `theme` (default `"dark"`): `"dark"` or `"light"`, to suit your terminal's background.
- `warn_at` (default `70`): percent used, from 1 to 100, at which a bar turns yellow. For context, it is also when
  `/compact` is suggested.
- `crit_at` (default `90`): percent used, from 1 to 100, at which a bar turns red. For context, it is also when
  `/compact` is urged.
- `cost_steps` (default `[5, 10, 20]`): three amounts in dollars, lowest first, at which the cost turns yellow, orange
  and red.
- `cold_tokens` (default `50000`): once the prompt cache is cold, suggest a new session if at least this many tokens
  would have to be cached again.
- `max_name` (default `30`): longest folder, branch or session name, from 8 to 60 characters, before it is shortened
  with `…`. Above 30, rows can be too wide for very narrow windows.

How often it refreshes is `refreshInterval`, in seconds, in the `statusLine` entry of Claude Code's `settings.json`.

The light theme looks like this:

![The status line in the light theme](preview-light.png)

## Your own colours

Edit `THEMES` near the top of `statusline.py`. Each number is from the
[256-colour chart](https://en.wikipedia.org/wiki/ANSI_escape_code#8-bit). `git pull` may then report a conflict, so
keep a copy of your colours.
