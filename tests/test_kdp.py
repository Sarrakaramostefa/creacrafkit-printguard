"""KDP profile, trim inference, spine calculator and cover checks (v0.2.0)."""

from pathlib import Path

import pytest

from pdf_factory import make_pdf
from printguard.checker import check_pdf
from printguard.cli import main
from printguard.kdp import (
    full_cover_size_in,
    gutter_margin_in,
    infer_trim_in,
    interior_page_size_in,
    spine_width_in,
)
from printguard.profiles import load_profile


def codes(report):
    return {i.code for i in report.issues}


def test_gutter_table():
    assert gutter_margin_in(24) == 0.375
    assert gutter_margin_in(150) == 0.375
    assert gutter_margin_in(151) == 0.5
    assert gutter_margin_in(300) == 0.5
    assert gutter_margin_in(500) == 0.625
    assert gutter_margin_in(700) == 0.75
    assert gutter_margin_in(828) == 0.875
    assert gutter_margin_in(23) is None
    assert gutter_margin_in(829) is None


def test_interior_bleed_geometry_and_trim_inference():
    assert interior_page_size_in(8.5, 11, True) == (8.625, 11.25)
    assert interior_page_size_in(6, 9, True) == (6.125, 9.25)
    assert infer_trim_in(8.625, 11.25) == (8.5, 11.0)


def test_spine_factors():
    assert spine_width_in(300, "white") == pytest.approx(0.6756)
    assert spine_width_in(300, "cream") == pytest.approx(0.75)
    assert spine_width_in(300, "premium-color") == pytest.approx(0.7041)
    assert spine_width_in(300, "groundwood") == pytest.approx(0.705)
    assert spine_width_in(300, "standard-color") == pytest.approx(0.6756)
    with pytest.raises(ValueError):
        spine_width_in(100, "cardboard")


def test_full_cover_size():
    cover = full_cover_size_in(8.5, 11, 100, "white")
    assert cover["spine_width_in"] == pytest.approx(0.2252)
    assert cover["cover_width_in"] == pytest.approx(17.4752)
    assert cover["cover_height_in"] == pytest.approx(11.25)
    assert cover["spine_text_allowed"] is True
    assert full_cover_size_in(6, 9, 50)["spine_text_allowed"] is False


def test_kdp_interior_accepts_bleed_page_and_infers_trim(tmp_path: Path):
    pdf = make_pdf(tmp_path / "book.pdf",
                   pages=[{"width_in": 8.625, "height_in": 11.25}] * 24)
    profile = load_profile("kdp-paperback")
    profile.trim_width_in, profile.trim_height_in = 8.5, 11.0
    report = check_pdf(pdf, profile)
    assert "trim_size_mismatch" not in codes(report)
    assert report.pages[0]["inferred_trim_in"]["width_in"] == 8.5
    assert "kdp_margins" in codes(report)


def test_kdp_interior_min_and_even_pages(tmp_path: Path):
    pdf = make_pdf(tmp_path / "short.pdf",
                   pages=[{"width_in": 8.625, "height_in": 11.25}] * 23)
    profile = load_profile("kdp-paperback")
    profile.trim_width_in, profile.trim_height_in = 8.5, 11.0
    report = check_pdf(pdf, profile)
    assert "too_few_pages" in codes(report)
    assert "odd_page_count" in codes(report)


def test_kdp_cover_size_and_spine_text(tmp_path: Path):
    good = make_pdf(tmp_path / "cover.pdf",
                    pages=[{"width_in": 17.4752, "height_in": 11.25,
                            "bleed_box": True}])
    profile = load_profile("kdp-cover")
    profile.trim_width_in, profile.trim_height_in = 8.5, 11.0
    profile.page_count, profile.paper, profile.spine_text = 100, "white", True
    report = check_pdf(good, profile)
    assert "kdp_cover_size_mismatch" not in codes(report)
    assert "kdp_cover_expected" in codes(report)

    thin = load_profile("kdp-cover")
    thin.trim_width_in, thin.trim_height_in = 8.5, 11.0
    thin.page_count, thin.spine_text = 50, True
    report = check_pdf(good, thin)
    assert "kdp_spine_text_not_allowed" in codes(report)
    assert "kdp_cover_size_mismatch" in codes(report)


def test_spine_cli(capsys):
    assert main(["spine", "--pages", "300", "--paper", "cream",
                 "--trim", "6x9"]) == 0
    out = capsys.readouterr().out
    assert "0.75" in out and "13 x 9.25" in out
    assert main(["spine", "--pages", "300", "--paper", "nope"]) == 2
