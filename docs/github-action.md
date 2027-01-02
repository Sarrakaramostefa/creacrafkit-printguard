# GitHub Action

PrintGuard ships a composite GitHub Action (`action.yml` at the
repository root) so book PDFs can be preflight-checked in CI on every
push or pull request. The action installs PrintGuard from its own
checkout (`github.action_path`) — it does not need a PyPI release —
and runs `printguard check` on the runner. Your PDFs never leave the
runner; PrintGuard itself uploads nothing. (The optional artifact
upload stores only the JSON report in your workflow run.)

> Status (v0.10.0): the action is implemented and released
> locally (YAML parses, shell reviewed, inputs passed via environment
> variables). It becomes usable by other repositories once this
> version is pushed and tagged; pin to a tag such as `@v0.10.0` when
> available, or `@main` for the latest code.

## Quick start

Copy [`examples/github-actions/printguard.yml`](../examples/github-actions/printguard.yml)
to `.github/workflows/printguard.yml` in your repository and adjust
the paths and profile:

```yaml
name: PrintGuard

on:
  push:
    paths: ["books/**/*.pdf"]
  pull_request:
    paths: ["books/**/*.pdf"]

permissions:
  contents: read

jobs:
  printguard:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: Sarrakaramostefa/creacrafkit-printguard@v0.10.0
        with:
          files: |
            books/interior.pdf
            books/cover.pdf
          profile: kdp-paperback
          trim: 8.5x11
          upload-artifact: "true"
```

The step fails the job when PrintGuard finds check errors (exit 1)
or a usage/input error (exit 2), so it works as a merge gate. A
passing report is generic preflight only — it does not guarantee a
print provider will accept the file.

## Inputs

| Input | Required | Default | Meaning |
|---|---|---|---|
| `files` | yes | — | PDF files and/or directories, **one path per line**. Directories are scanned for `*.pdf`. Paths are literal; shell globs are not expanded. |
| `profile` | no | `generic` | Built-in profile (e.g. `kdp-paperback`, `kdp-cover`, `coloring-book`, `interior-bw`) or a path to a custom JSON profile in your repo. See [profiles.md](profiles.md). |
| `trim` | no | profile default | Target trim size, e.g. `8.5x11` or `216x279mm`. |
| `extra-args` | no | — | Extra `printguard check` flags, space-separated, e.g. `--strict-warnings --min-dpi 300`. Simple flags/values only; quoted values containing spaces are not supported. |
| `python-version` | no | `3.12` | Python for the runner (3.9+; 3.10+ recommended, see the pypdf floor note in `pyproject.toml`). |
| `report-path` | no | `printguard-report.json` | Where the JSON report is written, relative to the workspace. |
| `upload-artifact` | no | `false` | `true` uploads the JSON report as a workflow artifact (only when a fresh valid JSON report exists; includes exit 1 findings, excludes exit 2). |
| `artifact-name` | no | `printguard-report` | Artifact name for the uploaded report. |

One profile/trim applies to every file in a single step. For an
interior and a cover with different profiles, use two steps (each
with its own `report-path`/`artifact-name`).

## Outputs

| Output | Meaning |
|---|---|
| `exit-code` | `0` pass, `1` check errors, `2` usage/input error. |
| `report-path` | Path of the JSON report that was written. |

Note: because the step exits with PrintGuard's code, later steps
that should run even on failure need `if: always()` (or
`if: failure()`), as the built-in artifact upload does.

## Security notes

- Inputs reach the shell **only through environment variables** and
  are quoted/array-expanded; no `${{ inputs.* }}` interpolation
  happens inside `run:` scripts, so a crafted path or flag cannot
  inject shell commands. `extra-args` is intentionally word-split
  into individual arguments — treat it as trusted workflow-author
  input, like any other workflow setting.
- The action needs no secrets and no write permissions. The example
  workflow sets `permissions: contents: read`.
- Encrypted PDFs: pass the password through a secret-backed
  environment variable and `--password-env` in `extra-args`, e.g.
  set `PRINTGUARD_PDF_PASSWORD` from `secrets` in the step `env:`
  and add `--password-env PRINTGUARD_PDF_PASSWORD`. Never put a
  password in `extra-args` itself.
- Pin third-party actions (`actions/checkout`,
  `actions/setup-python`, `actions/upload-artifact`) and PrintGuard
  itself to tags or full commit SHAs according to your policy.


### Report safety

Choose a new report path for each check. Existing paths are refused, even
if they are old reports. The action reserves output and format controls;
fix and overwrite options are not supported in `extra-args`. Reports are
not printed into workflow logs. Opt-in artifact uploads stage only a fresh
validated JSON report under a generated path; an exit-2 failure does not
upload or expose a previous file. As always, use trusted runner directories
and review diagnostic content before enabling uploads.
