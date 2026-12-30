# Contributing to CreaCrafKit PrintGuard

Thanks for helping make print preflight friendlier for independent publishers.

## Development setup

```bash
git clone <repository-url>
cd creacrafkit-printguard
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q
```

The test-suite also runs with the standard library only:
`python -m unittest discover -s tests` (after installing the package).

## Guidelines

- **Honesty over coverage.** Never report a value you cannot actually
  determine (font embedding, DPI, …). Report `null` plus a certainty label
  instead of guessing. See `docs/limitations.md`.
- **Local-only.** No network calls, no telemetry, no uploading user files.
- **No binary fixtures.** Generate test PDFs programmatically (see
  `tests/pdf_factory.py`); do not commit copyrighted sample books.
- **Stable contracts.** Issue codes, JSON schema fields, and exit codes are
  public API — changing them needs a changelog entry.
- Keep dependencies minimal; new runtime dependencies need a clear reason
  and a permissive license (MIT/BSD/Apache-2.0).
- Add tests for every new check: a passing case and a failing case.

## Pull requests

Use the pull-request template, keep changes focused, and make sure CI is green.
By contributing you agree that your contributions are licensed under the MIT
License.
