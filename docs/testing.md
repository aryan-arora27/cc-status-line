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

GitHub runs them on Linux and macOS, with Python 3.8, 3.12 and 3.14, for every push and pull request
(`.github/workflows/tests.yml`). [See the results](https://github.com/aryan-arora27/cc-status-line/actions/workflows/tests.yml).

**Not proven:** WSL hasn't been tried. On macOS the tests run, but nobody has checked how it looks
inside Claude Code there. The data for API keys, cloud providers and spend limits follows Claude
Code's documentation and hasn't been checked against a real account of each kind. How the colours look depends on your
terminal.
