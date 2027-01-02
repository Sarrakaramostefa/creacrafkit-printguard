import os
from unittest.mock import patch

import pytest

from printguard.output_safety import publish_temp, write_report


def test_report_no_clobber_and_explicit_replace(tmp_path):
    path = tmp_path / "report.json"
    write_report(path, "first")
    with pytest.raises(FileExistsError):
        write_report(path, "second")
    assert path.read_text() == "first"
    write_report(path, "second", replace=True)
    assert path.read_text() == "second"
    assert not list(tmp_path.glob(".printguard-report-*"))


def test_report_replacement_does_not_modify_hardlink_target(tmp_path):
    original = tmp_path / "original.pdf"
    original.write_bytes(b"original bytes")
    alias = tmp_path / "report.json"
    try:
        os.link(original, alias)
    except OSError:
        pytest.skip("hard links unavailable")
    write_report(alias, "report", replace=True)
    assert original.read_bytes() == b"original bytes"
    assert alias.read_text() == "report"


def test_no_clobber_race(tmp_path):
    temp = tmp_path / "temp"
    temp.write_bytes(b"new")
    dest = tmp_path / "dest"
    dest.write_bytes(b"concurrent writer")
    with pytest.raises(FileExistsError):
        publish_temp(temp, dest)
    assert dest.read_bytes() == b"concurrent writer"
    assert temp.read_bytes() == b"new"


def test_no_unsafe_fallback_and_cleanup(tmp_path):
    dest = tmp_path / "report"
    with patch("printguard.output_safety.os.link", side_effect=OSError("unsupported")):
        with pytest.raises(OSError):
            write_report(dest, "data")
    assert not dest.exists()
    assert not list(tmp_path.glob(".printguard-report-*"))
