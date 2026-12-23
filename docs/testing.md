# Testing

```bash
python3 -m unittest
```

No packages are needed. The tests use made-up data and temporary folders, and never touch your settings.

- `test_statusline.py`: every layout and terminal width from 49 to 259 columns, each kind of plan, first run, missing
  and malformed data, both colour themes, suggestions, `config.json`, git states, and the links and settings in these
  docs.
- `test_install.py`: runs the real installer with a made-up home folder. It covers new users, existing settings,
  another status line, damaged files, symlinks, uninstalling, and folder names with spaces and quotes.

They pass on Linux with Python 3.8, 3.12 and 3.14.

**Not proven:** macOS and WSL haven't been tried. The data for API keys, cloud providers and spend limits follows Claude
Code's documentation and hasn't been checked against a real account of each kind. How the colours look depends on your
terminal.
