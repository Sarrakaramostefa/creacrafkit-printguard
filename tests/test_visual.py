"""Original synthetic fixtures and failure-path tests for visual preflight."""
import json
import subprocess
from unittest.mock import patch

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from printguard.cli import main
from printguard.visual import scan_visual, run_visual, validate_config, _supported_pillow_version


def config(**kwargs):
    return {"mode": "coloring", "dpi": 72, "max_pages": 20,
            "max_total_pixels": 2_000_000, "single_sided_start": None, **kwargs}


def fixture_pdf(tmp_path, streams):
    writer = PdfWriter()
    for stream in streams:
        page = writer.add_blank_page(200, 200)
        if stream:
            contents = DecodedStreamObject()
            contents.set_data(stream)
            page[NameObject("/Contents")] = writer._add_object(contents)
    path = tmp_path / "sample.pdf"
    with path.open("wb") as output:
        writer.write(output)
    return path


BLACK = b"0 g 20 20 60 60 re f"
RED = b"1 0 0 rg 20 20 60 60 re f"
FAINT = b"0.8 g 20 20 60 60 re f"


def requires_renderer():
    pytest.importorskip("pypdfium2")
    pytest.importorskip("PIL")


def codes(result):
    return {item["code"] for item in result["findings"]}


@pytest.mark.parametrize("key,value", [
    ("dpi", 0), ("dpi", 301), ("dpi", float("nan")),
    ("max_pages", 0), ("max_pages", 2001), ("max_total_pixels", 0),
    ("max_total_pixels", 1_000_000_001), ("single_sided_start", 0),
    ("mode", "invalid"),
])
def test_invalid_config(key, value):
    with pytest.raises(ValueError):
        validate_config(config(**{key: value}))


def test_timeout_is_incomplete(tmp_path):
    path = tmp_path / "dummy.pdf"
    with patch("printguard.visual.subprocess.run",
               side_effect=subprocess.TimeoutExpired(["worker"], 1)):
        result = run_visual(path, config(), 1)
    assert result["status"] == "incomplete"
    assert "visual_timeout" in codes(result)


def test_worker_crash_and_malformed_output(tmp_path):
    path = tmp_path / "dummy.pdf"
    for worker in (subprocess.CompletedProcess([], 9, "", ""),
                   subprocess.CompletedProcess([], 0, "{}", "")):
        with patch("printguard.visual.subprocess.run", return_value=worker):
            result = run_visual(path, config(), 10)
        assert result["status"] == "incomplete"
        assert "visual_worker_failed" in codes(result)


def test_visual_metrics_duplicate_color_and_faint(tmp_path):
    requires_renderer()
    path = fixture_pdf(tmp_path, [b"", BLACK, BLACK, RED, FAINT, b""])
    before = path.read_bytes()
    result = scan_visual(path, config())
    assert result["status"] == "complete"
    assert len(result["pages"]) == 6
    assert result["pages"][0]["blank_candidate"]
    assert result["pages"][5]["blank_candidate"]
    assert result["pages"][1]["dark_fraction"] == pytest.approx(0.09, abs=0.003)
    assert result["pages"][1]["color_fraction"] == 0
    assert result["pages"][3]["color_fraction"] == pytest.approx(0.09, abs=0.003)
    dup = [item for item in result["findings"]
           if item["code"] == "visual_duplicate_raster"]
    assert len(dup) == 1 and dup[0]["page"] == 3 and dup[0]["first_page"] == 2
    assert "visual_colored_pixels" in codes(result)
    assert "visual_faint_marks" in codes(result)
    assert path.read_bytes() == before


def test_single_sided_parity(tmp_path):
    requires_renderer()
    path = fixture_pdf(tmp_path, [BLACK, b"", b"", RED])
    result = scan_visual(path, config(single_sided_start=1))
    matches = {(item["code"], item.get("page")) for item in result["findings"]}
    assert ("visual_missing_art_candidate", 3) in matches
    assert ("visual_unexpected_reverse_marks", 4) in matches
    assert ("visual_missing_art_candidate", 1) not in matches


def test_limits_are_incomplete(tmp_path):
    requires_renderer()
    path = fixture_pdf(tmp_path, [BLACK, RED])
    result = scan_visual(path, config(max_pages=1))
    assert result["status"] == "incomplete"
    assert "visual_page_limit" in codes(result)
    assert len(result["pages"]) == 1
    result = scan_visual(path, config(max_total_pixels=30_000))
    assert result["status"] == "incomplete"
    assert "visual_total_pixel_limit" in codes(result)
    assert not result["pages"]


def test_real_cli_worker_and_exit_codes(tmp_path, capsys):
    requires_renderer()
    path = fixture_pdf(tmp_path, [RED])
    args = ["visual", str(path), "--mode", "coloring", "--dpi", "72", "--format", "json"]
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "complete"
    assert main(args + ["--strict-warnings"]) == 1
    capsys.readouterr()
    assert main(args + ["--max-total-pixels", "1"]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "incomplete"


def test_damaged_pdf_fails_closed(tmp_path):
    requires_renderer()
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.7\nnot a document")
    result = run_visual(path, config(), 15)
    assert result["status"] == "incomplete"
    assert "visual_open_failed" in codes(result)


@pytest.mark.parametrize("version_string", ["12.0.0", "12.3.0", "13.0.0rc1",
                                            "13.0.0.dev1", "14.0.0", "invalid"])
def test_reject_unsupported_pillow_versions(version_string):
    assert not _supported_pillow_version(version_string)


@pytest.mark.parametrize("version_string", ["13.0.0", "13.1.2", "13.0.0.post1"])
def test_accept_stable_pillow_versions(version_string):
    assert _supported_pillow_version(version_string)


def test_old_pillow_refused_before_parsing(tmp_path):
    path = tmp_path / "input.pdf"
    path.write_bytes(b"%PDF-1.7\noriginal sentinel")
    before = path.read_bytes()
    with patch("importlib.metadata.version", return_value="12.3.0"):
        result = scan_visual(path, config())
    assert result["status"] == "incomplete"
    assert "visual_pillow_version_unsupported" in codes(result)
    assert not result["pages"]
    assert path.read_bytes() == before
