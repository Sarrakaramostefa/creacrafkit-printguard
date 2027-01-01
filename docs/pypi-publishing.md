# PyPI publishing (maintainer checklist)

The project has published v0.10.0 using PyPI Trusted Publishing (OIDC).
The workflow is `.github/workflows/publish.yml` and the environment is
`pypi`. Never store a long-lived PyPI token or password in this repository.

## Release procedure (v0.11.0 onward)

1. Bump the version in `pyproject.toml` and `src/printguard/__init__.py`
   together, and add a dated CHANGELOG section.
2. Open a PR, review the diff, and require every CI job to pass.
   CI includes Linux, Windows, macOS and a clean wheel-install smoke check.
3. Merge the reviewed changes, then wait for CI on the exact main commit.
4. Create a GitHub tag and Release named `vX.Y.Z` from that exact
   commit. Use the changelog section as release notes.
5. The existing publish workflow validates the tag against metadata,
   runs tests, builds the sdist and wheel, checks both with twine,
   and uses `pypa/gh-action-pypi-publish` to publish via OIDC.
6. Verify the workflow and the public PyPI page before announcing
   the release. Do not overwrite an existing published version.

Install a released version with `python -m pip install creacrafkit-printguard`.
GitHub releases: https://github.com/Sarrakaramostefa/creacrafkit-printguard/releases
PyPI: https://pypi.org/project/creacrafkit-printguard/

## Blockers and recovery

If tag creation, a pending publisher or environment approval is needed,
use the repository owner's authorized GitHub/PyPI interface; do not
bypass protection or change billing. Retry a failed publish only on the
same validated tag, and check whether the version already exists on PyPI.

## Historical v0.10.0 preparation notes

The notes below document the original setup, before the first release.
They are historical, not instructions to recreate existing accounts.

## What was verified locally

```bash
python -m venv /tmp/pg-build-venv
/tmp/pg-build-venv/bin/pip install build twine
/tmp/pg-build-venv/bin/python -m build --outdir /tmp/pg-dist .
/tmp/pg-build-venv/bin/twine check /tmp/pg-dist/*
```

Result for 0.10.0 (rebuild before any real upload):

| Artifact | Approx. size |
|---|---|
| `creacrafkit_printguard-0.10.0-py3-none-any.whl` | ~105 KB |
| `creacrafkit_printguard-0.10.0.tar.gz` | ~181 KB |

Record exact sizes and SHA-256 (`sha256sum dist/*`) from the actual
release build — they change with any tree edit, including this file.

- `twine check`: **PASSED** for both artifacts.
- Wheel contains only the `printguard` package (13 modules), the
  `printguard` console script, `LICENSE`, and dist-info metadata
  (name, version, summary, author, SPDX `License-Expression: MIT`,
  keywords, classifiers, project URLs, `pypdf` floor). No tests,
  docs or examples in the wheel.
- Sdist (66 files) additionally carries README/README.ar, LICENSE,
  CHANGELOG, ROADMAP, `action.yml`, `docs/`, `examples/` and
  `tests/` via `MANIFEST.in`.
- Clean-venv test: installing the wheel into a fresh venv gives
  `printguard 0.10.0`, and `printguard check --profile
  coloring-book` on the generated sample PDF exits 0 with the
  expected warning-only report.

Metadata lives in `pyproject.toml` (PEP 621 + PEP 639 SPDX license;
build requires `setuptools>=77`). Bump `version` there **and**
`__version__` in `src/printguard/__init__.py` together — a test
enforces they match — and add a CHANGELOG entry. PyPI versions are
immutable: a version number can never be re-uploaded, even after
deleting files, so never test-upload the real version number.

## Trusted Publishing setup (one time, account holder)

1. Create a PyPI account (https://pypi.org/account/register/) and
   enable two-factor authentication. PyPI requires 2FA for
   publishing.
2. In PyPI → Account settings → Publishing, add a **pending
   publisher** (this is what reserves/claims the name before the
   first upload):
   - PyPI project name: `creacrafkit-printguard`
   - Owner: `Sarrakaramostefa`
   - Repository name: `creacrafkit-printguard`
   - Workflow name: `publish.yml`
   - Environment name: `pypi`
3. In the GitHub repository, create an environment named `pypi`
   (Settings → Environments). Optionally require a manual approval
   on that environment so every publish needs a human click.
4. Add the workflow below as `.github/workflows/publish.yml`
   (maintainer-approved push; it is deliberately **not** in the repo
   yet). Note: pushing files under `.github/workflows/` needs a
   token with the `workflow` scope.
5. Optional dry run: repeat steps 1–2 on TestPyPI
   (https://test.pypi.org — a separate account and pending
   publisher) and point the publish step at TestPyPI once, to see
   the rendered project page before the real first release.

## Prepared workflow (`.github/workflows/publish.yml`)

Kept here, not in `.github/workflows/`, until the maintainer
approves adding it. It builds from the tagged source, checks the
artifacts, and publishes via OIDC — no PyPI password or token is
stored anywhere.

```yaml
name: Publish to PyPI

on:
  release:
    types: [published]
  workflow_dispatch:

permissions:
  contents: read

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Build sdist and wheel
        run: |
          python -m pip install --disable-pip-version-check build twine
          python -m build
          twine check dist/*
      - uses: actions/upload-artifact@v4
        with:
          name: dist
          path: dist/

  publish:
    needs: build
    runs-on: ubuntu-latest
    environment:
      name: pypi
      url: https://pypi.org/project/creacrafkit-printguard/
    permissions:
      id-token: write  # OIDC token for Trusted Publishing; nothing else
    steps:
      - uses: actions/download-artifact@v4
        with:
          name: dist
          path: dist/
      - uses: pypa/gh-action-pypi-publish@release/v1
```

Release flow once set up: bump version + CHANGELOG, tag `vX.Y.Z`,
create a GitHub Release from the tag — the workflow builds and
publishes that exact version. The same tag also makes the GitHub
Action pinnable as `Sarrakaramostefa/creacrafkit-printguard@vX.Y.Z`
(see [github-action.md](github-action.md)).
