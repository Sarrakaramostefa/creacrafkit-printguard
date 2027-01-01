"""Synthetic ground-truth fixtures for experimental coloring geometry."""
import pytest
from printguard.line_art import analyze, thumbnail_mask, overlap
from printguard.visual import scan_visual, validate_config
from test_visual import config, fixture_pdf


def libs():
    pytest.importorskip("numpy")
    pytest.importorskip("scipy")
    return pytest.importorskip("PIL.Image"), pytest.importorskip("PIL.ImageDraw")


def test_closed_open_and_small_regions():
    Image, Draw = libs()
    with Image.new("RGB", (200, 200), "white") as im:
        draw = Draw.Draw(im)
        draw.rectangle((40, 40, 160, 160), outline="black", width=3)
        draw.rectangle((10, 10, 18, 18), outline="black", width=2)
        a = analyze(im, 144)
        assert a["enclosed_regions"] == 2
        assert a["tiny_regions"] == 1
        assert len(a["small_regions"]) == 1
        assert a["small_regions"][0]["bbox_px"] == [12, 12, 17, 17]
        draw.line((100, 39, 100, 43), fill="white")
        b = analyze(im, 144)
        assert b["enclosed_regions"] == 1
        assert b["gap_sensitive_region_increase"] >= 1


def test_width_and_density():
    Image, Draw = libs()
    values = []
    for width in (1, 7):
        with Image.new("RGB", (200, 200), "white") as im:
            Draw.Draw(im).line((20, 100, 180, 100), fill="black", width=width)
            a = analyze(im, 300)
            assert len(a["density_grid"]) == 3
            values.append(a["local_thickness"])
    assert values[0]["median_mm"] < values[1]["median_mm"]
    assert values[0]["thin_fraction"] > values[1]["thin_fraction"]


def test_blank_and_solid():
    Image, _ = libs()
    for color in ("white", "black"):
        with Image.new("RGB", (40, 40), color) as im:
            a = analyze(im, 144)
            assert a["enclosed_regions"] == 0
            assert a["ink_fraction"] == (0 if color == "white" else 1)
            if color == "white":
                assert a["local_thickness"] is None


def test_overlap_and_disjoint():
    Image, Draw = libs()
    with Image.new("RGB", (200, 200), "white") as a, Image.new("RGB", (200, 200), "white") as b:
        Draw.Draw(a).rectangle((15, 15, 70, 70), fill="black")
        Draw.Draw(b).rectangle((130, 130, 185, 185), fill="black")
        ma, mb = thumbnail_mask(a), thumbnail_mask(b)
        assert overlap(ma, ma) == 1
        assert overlap(ma, mb) == 0
        Draw.Draw(a).rectangle((35, 35, 38, 38), fill="white")
        assert overlap(ma, thumbnail_mask(a)) >= .90


def test_invalid_options():
    for cfg in (config(line_art=True, mode="general"), config(line_art=True, dpi=36),
                config(line_art="true")):
        with pytest.raises(ValueError):
            validate_config(cfg)


def test_visual_integration(tmp_path):
    libs()
    pytest.importorskip("pypdfium2")
    pdf = fixture_pdf(tmp_path, [b"0 G 2 w 30 30 140 140 re S", b"",
                                b"0 G 2 w 30 30 140 140 re S"])
    before = pdf.read_bytes()
    r = scan_visual(pdf, config(line_art=True, single_sided_start=1))
    assert r["status"] == "complete"
    assert r["pages"][0]["line_art"]["enclosed_regions"] == 1
    assert "line_art" not in r["pages"][1]
    assert r["pages"][2]["line_art"]["enclosed_regions"] == 1
    assert pdf.read_bytes() == before


def test_downsampling_and_component_limit(monkeypatch):
    Image, Draw = libs()
    with Image.new("RGB", (100, 100), "white") as im:
        Draw.Draw(im).rectangle((20, 20, 80, 80), outline="black", width=4)
        monkeypatch.setattr("printguard.line_art.MAX_PIXELS", 2500)
        assert analyze(im, 144)["analysis_size_px"] == [50, 50]
        monkeypatch.setattr("printguard.line_art.MAX_COMPONENTS", 1)
        with pytest.raises(ValueError, match="component budget"):
            analyze(im, 144)
