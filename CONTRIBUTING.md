# Contributing

Thanks for taking a look. This is a working tool for one specific setup
(Windows + Materials Studio 20.1/24.1), so the bar for changes is: does it hold
on a real install?

## Before you open a PR

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check src tests
```

Both must be clean. CI runs `ruff` on Linux and `pytest` on Windows for Python
3.10, 3.11 and 3.12.

## What makes a good change

- **Keep the tool contract.** Tool names, parameter names and defaults are part
  of the public API. Renames need a deprecation path, and names must stay under
  37 characters so `mcp__materials-studio-pro__<tool>` fits the 64-character
  client limit (`tests/test_docs.py` enforces this).
- **One behaviour, one place.** Perl is emitted only by `perlgen.py`; job
  execution only by `job.py`; envelope parsing only by `envelope.py`.
- **Test behaviour, not strings.** Assert that a generated script calls
  `Documents->Import` and is balanced, not that it matches byte for byte.
- **Say what you measured.** If you changed a MaterialsScript call, note the
  Materials Studio version you verified it on.

## Reporting a bug

Include the tool name, the arguments (redact paths), the returned `error`, and
the tail of `scriptMatStudioLog.htm` from the job directory. The server copies
that reason into the reply, so it is usually enough to see what happened.
