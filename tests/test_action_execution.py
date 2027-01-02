"""Execute the composite action's check shell using synthetic local files."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pdf_factory import make_pdf


def run_check(tmp_path, report, files, extra="", upload="false"):
    if sys.platform == "win32" or not shutil.which("bash"):
        pytest.skip("Bash action-shell execution tested on Unix")
    text = (Path(__file__).resolve().parents[1] / "action.yml").read_text(encoding="utf-8")
    script = text.split("    - name: Run PrintGuard check", 1)[1].split("      run: |\n", 1)[1].split("\n    - name:", 1)[0]
    script = "\n".join(line[8:] for line in script.splitlines())
    output = tmp_path / "github-output"
    output.write_text("", encoding="utf-8")
    env = dict(os.environ, PG_PROFILE="generic", PG_TRIM="", PG_FILES=str(files),
               PG_REPORT_PATH=str(report), PG_EXTRA_ARGS=extra, PG_UPLOAD=upload,
               GITHUB_OUTPUT=str(output), RUNNER_TEMP=str(tmp_path))
    result = subprocess.run(["bash", "-c", script], cwd=tmp_path, env=env,
                            capture_output=True, text=True, timeout=30)
    return result, output.read_text(encoding="utf-8")


def test_existing_file_never_logged_or_staged(tmp_path):
    report = tmp_path / "original.pdf"
    report.write_bytes(b"PRIVATE_SENTINEL")
    r, out = run_check(tmp_path, report, report, upload="true")
    assert r.returncode == 2
    assert "PRIVATE_SENTINEL" not in r.stdout + r.stderr
    assert report.read_bytes() == b"PRIVATE_SENTINEL"
    assert "artifact-path=" not in out


def test_fresh_report_staged_only_on_opt_in(tmp_path):
    pdf = make_pdf(tmp_path / "sample.pdf", [{}])
    report = tmp_path / "report.json"
    r, out = run_check(tmp_path, report, pdf, upload="true")
    assert r.returncode == 0, r.stderr + r.stdout
    stage = next(line.split("=",1)[1] for line in out.splitlines() if line.startswith("artifact-path="))
    assert Path(stage).read_bytes() == report.read_bytes()
    assert "creacrafkit-printguard" not in r.stdout


def test_refuse_fix_mode_and_newline_path(tmp_path):
    pdf = make_pdf(tmp_path / "sample.pdf", [{}])
    report = tmp_path / "report.json"
    r, out = run_check(tmp_path, report, pdf, extra="--fix")
    assert r.returncode == 2
    assert not report.exists()
    r, out = run_check(tmp_path, str(report)+"\ninjected=1", pdf)
    assert r.returncode == 2
    assert "injected=1" not in out


def test_action_shell_syntax():
    if sys.platform == "win32" or not shutil.which("bash"):
        pytest.skip("Bash syntax check tested on Unix")
    text = (Path(__file__).resolve().parents[1] / "action.yml").read_text(encoding="utf-8")
    script = text.split("    - name: Run PrintGuard check", 1)[1].split("      run: |\n", 1)[1].split("\n    - name:", 1)[0]
    checked = subprocess.run(["bash", "-n"], input="\n".join(line[8:] for line in script.splitlines()),
                             text=True, capture_output=True, timeout=10)
    assert checked.returncode == 0, checked.stderr


def test_no_upload_without_opt_in(tmp_path):
    pdf = make_pdf(tmp_path / "sample.pdf", [{}])
    report = tmp_path / "report.json"
    r, out = run_check(tmp_path, report, pdf)
    assert r.returncode == 0, r.stderr
    assert report.is_file()
    assert "artifact-path=" not in out


@pytest.mark.parametrize("extra", ["--over", "--fi", "-oother.json", "--fo html", "--output=other.json"])
def test_refuse_output_and_fix_controls(tmp_path, extra):
    pdf = make_pdf(tmp_path / "sample.pdf", [{}])
    report = tmp_path / "report.json"
    r, out = run_check(tmp_path, report, pdf, extra=extra, upload="true")
    assert r.returncode == 2
    assert "syntax error" not in r.stderr
    assert not report.exists()
    assert "artifact-path=" not in out
