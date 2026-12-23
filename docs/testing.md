# Testing

```bash
python3 -m unittest
```

The tests cover all three layouts, equal bars, steady columns, row width from 49 to 259 columns, first run, missing and malformed fields, limits that
have already reset, colours, advice rules, cache states, directory, branch and changes (using temporary git
repositories), unreadable input, and the links and settings in these docs. They use made-up
data and never touch your settings.

**Not proven:** how it looks inside Claude Code's footer, and in terminals other than the author's. Check those by eye.
