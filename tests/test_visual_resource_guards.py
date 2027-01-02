"""Synthetic regression tests for strip metrics and renderer dependency guards."""
import hashlib
import random
from unittest.mock import patch

import pytest

from printguard.visual import _metrics, _supported_pdfium_version, scan_visual
from test_visual import config


@pytest.mark.parametrize("width,height,budget", [(1, 1, 1), (19, 37, 100),
                                                   (101, 3, 10), (23, 101, 250)])
def test_strip_metrics_match_reference(monkeypatch, width, height, budget):
    Image = pytest.importorskip("PIL.Image")
    rng = random.Random(54)
    data = bytes(rng.randrange(256) for _ in range(width * height * 3))
    with Image.frombytes("RGB", (width, height), data) as im:
        monkeypatch.setattr("printguard.visual.METRIC_STRIP_PIXELS", budget)
        result = _metrics(im)
        pixels = list(im.getdata())
        count = width * height
        with im.convert("L") as gray:
            dark = sum(gray.histogram()[:128])
        nonwhite = sum(min(pixel) < 245 for pixel in pixels)
        color = sum(max(pixel) - min(pixel) > 12 for pixel in pixels)
        expected_hash = hashlib.sha256(
            f"{width}x{height}:RGB:".encode("ascii") + data).hexdigest()
        assert result == {
            "width_px": width, "height_px": height,
            "dark_fraction": round(dark / count, 6),
            "nonwhite_fraction": round(nonwhite / count, 6),
            "color_fraction": round(color / count, 6),
            "blank_candidate": nonwhite / count <= .001,
            "raster_sha256": expected_hash,
        }
        assert im.tobytes() == data


def test_blank_and_color_thresholds(monkeypatch):
    Image = pytest.importorskip("PIL.Image")
    monkeypatch.setattr("printguard.visual.METRIC_STRIP_PIXELS", 70)
    with Image.new("RGB", (10, 100), "white") as im:
        im.putpixel((0, 0), (244, 255, 255))
        result = _metrics(im)
        assert result["blank_candidate"]
        assert result["color_fraction"] == 0
        im.putpixel((9, 99), (242, 255, 255))
        result = _metrics(im)
        assert not result["blank_candidate"]
        assert result["color_fraction"] == .001


@pytest.mark.parametrize("version", ["5.16.1", "5.16.2", "5.20.0", "5.16.1.post1"])
def test_supported_pdfium(version):
    assert _supported_pdfium_version(version)


@pytest.mark.parametrize("version", ["5.16.0", "5.8.0", "4.30.0", "6.0.0",
                                    "5.16.1rc1", "5.16.1.dev1", "invalid"])
def test_unsupported_pdfium(version):
    assert not _supported_pdfium_version(version)


def test_old_pdfium_refused_before_parsing(tmp_path):
    path = tmp_path / "input.pdf"
    original = b"%PDF-1.7\noriginal sentinel"
    path.write_bytes(original)
    with patch("importlib.metadata.version",
               side_effect=lambda name: {"Pillow": "13.0.0", "pypdfium2": "5.8.0"}[name]):
        result = scan_visual(path, config())
    assert result["status"] == "incomplete"
    assert result["findings"][0]["code"] == "visual_pdfium_version_unsupported"
    assert not result["pages"]
    assert path.read_bytes() == original
