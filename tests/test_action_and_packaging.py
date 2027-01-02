"""v0.10.0: GitHub Action + PyPI readiness guards.

These tests use only the standard library (no PyYAML dependency):
they check the action/example files exist with the documented
inputs, that inputs are never interpolated into `run:` scripts
(script-injection guard), and that packaging metadata stays complete
and version-consistent.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    path = ROOT / rel
    assert path.is_file(), f"missing {rel}"
    return path.read_text(encoding="utf-8")


def test_action_yml_exists_with_documented_inputs():
    text = _read("action.yml")
    assert 'using: "composite"' in text
    for name in (
        "files",
        "profile",
        "trim",
        "extra-args",
        "python-version",
        "report-path",
        "upload-artifact",
        "artifact-name",
    ):
        assert re.search(rf"^  {re.escape(name)}:", text, re.M), name
    # files is the one required input.
    assert re.search(r"^  files:\n(?:.*\n)*?    required: true", text, re.M)
    # Outputs are wired to the check step.
    assert "steps.check.outputs.exit-code" in text
    assert "steps.check.outputs.report-path" in text


def test_action_installs_from_action_path_and_uploads_optionally():
    text = _read("action.yml")
    assert "github.action_path" in text
    assert "actions/setup-python@" in text
    assert "actions/upload-artifact@" in text
    assert "inputs.upload-artifact == 'true'" in text
    assert "always()" in text  # report uploads even when the check fails


def test_action_run_scripts_have_no_input_interpolation():
    """Script-injection guard: inputs must reach the shell via env:."""
    text = _read("action.yml")
    in_run_block = False
    run_indent = None
    for line in text.splitlines():
        stripped = line.lstrip()
        indent = len(line) - len(stripped)
        if re.match(r"run:\s*\|", stripped):
            in_run_block = True
            run_indent = indent
            continue
        if in_run_block:
            if stripped and indent <= run_indent:
                in_run_block = False
            else:
                assert "${{" not in line, f"interpolation in run block: {line}"
    # And the env: wiring for every shell-consumed input exists.
    for var in ("PG_FILES", "PG_PROFILE", "PG_TRIM", "PG_EXTRA_ARGS",
                "PG_REPORT_PATH", "ACTION_PATH"):
        assert re.search(rf"^\s+{var}:", text, re.M), var


def test_example_workflow_exists_outside_github_workflows():
    text = _read("examples/github-actions/printguard.yml")
    assert "Sarrakaramostefa/creacrafkit-printguard@" in text
    assert "actions/checkout@" in text
    assert "files:" in text
    # The example must not be an active workflow in this repo.
    workflows = ROOT / ".github" / "workflows"
    if workflows.is_dir():
        names = {p.name for p in workflows.iterdir()}
        assert "printguard.yml" not in names


def test_publish_workflow_trusted_publishing_safeguards():
    """publish.yml exists intentionally (PyPI Trusted Publishing)."""
    text = _read(".github/workflows/publish.yml")
    assert "pypa/gh-action-pypi-publish@" in text
    # Environment gate for the pending/trusted publisher.
    assert re.search(r"environment:\s*\n\s+name:\s*pypi\b", text)
    # id-token: write granted exactly once, inside the publish job only.
    assert text.count("id-token: write") == 1
    publish_section = text.split("\n  publish:", 1)[1]
    assert "id-token: write" in publish_section
    build_section = text.split("\n  publish:", 1)[0]
    assert "id-token" not in build_section
    # No stored PyPI token/password anywhere in the workflow.
    for forbidden in ("PYPI_API_TOKEN", "password:", "secrets."):
        assert forbidden not in text, forbidden


def test_action_docs_exist():
    doc = _read("docs/github-action.md")
    for token in ("files", "profile", "extra-args", "exit-code",
                  "upload-artifact"):
        assert token in doc
    assert "docs/github-action.md" in _read("README.md")


def test_pyproject_metadata_complete_and_version_consistent():
    text = _read("pyproject.toml")
    version = re.search(r'^version = "([^"]+)"', text, re.M).group(1)
    init = _read("src/printguard/__init__.py")
    assert f'__version__ = "{version}"' in init
    for token in (
        'name = "creacrafkit-printguard"',
        'readme = { file = "README.md", content-type = "text/markdown" }',
        'license = "MIT"',
        'license-files = ["LICENSE"]',
        "authors =",
        "keywords =",
        "classifiers =",
        "[project.urls]",
        "Repository =",
        "Issues =",
        "Changelog =",
        'printguard = "printguard.cli:main"',
    ):
        assert token in text, token
    changelog = _read("CHANGELOG.md")
    assert f"## [{version}]" in changelog


def test_pypi_publishing_doc_has_trusted_publishing_and_blockers():
    doc = _read("docs/pypi-publishing.md")
    for token in ("Trusted Publishing", "pending publisher",
                  "id-token: write", "pypi-publish", "Blockers"):
        assert token in doc, token


def test_action_terminates_options_before_file_paths():
    assert 'printguard "${args[@]}" -- "${file_args[@]}"' in _read("action.yml")


def test_publish_checks_tag_and_tests_before_build():
    text = _read(".github/workflows/publish.yml")
    assert "startsWith(github.ref, 'refs/tags/v')" in text
    assert 'GITHUB_REF_NAME' in text
    assert 'python -m pytest -q' in text
    assert text.index('python -m pytest -q') < text.index('python -m build')
    assert 'twine check --strict' in text


def test_ci_validates_clean_wheel():
    text = _read(".github/workflows/ci.yml")
    for token in ("python -m build", "twine check --strict",
                  "python -m venv", "dist/*.whl", "printguard\" --version"):
        assert token in text


def test_visual_dependency_security_floor():
    text = _read("pyproject.toml")
    assert text.count("Pillow>=13.0.0,<14") == 2
    assert "Pillow>=12" not in text


def test_action_never_logs_or_uploads_stale_report():
    text = _read("action.yml")
    assert 'cat "$PG_REPORT_PATH"' not in text
    assert '-e "$PG_REPORT_PATH" || -L "$PG_REPORT_PATH"' in text
    assert 'steps.check.outputs.artifact-path' in text
    assert 'path: ${{ steps.check.outputs.artifact-path }}' in text
    assert 'path: ${{ inputs.report-path }}' not in text
    assert 'cp -- "$PG_REPORT_PATH" "$stage/report.json"' in text
    assert 'args+=(--format json --output "$PG_REPORT_PATH")' in text
