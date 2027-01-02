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


def test_kdp_cover_correct_cover_has_no_error_or_warning(tmp_path: Path):
    # Regression (independent audit 2027-01-02, P1-1): a correct full
    # wraparound cover was failed by the generic trim/bleed checks, which
    # compared the whole cover page against the single-book trim.
    good = make_pdf(tmp_path / "cover.pdf",
                    pages=[{"width_in": 17.4752, "height_in": 11.25,
                            "bleed_box": True}])
    profile = load_profile("kdp-cover")
    profile.trim_width_in, profile.trim_height_in = 8.5, 11.0
    profile.page_count, profile.paper = 100, "white"
    report = check_pdf(good, profile)
    assert "trim_size_mismatch" not in codes(report)
    assert "insufficient_bleed" not in codes(report)
    assert "missing_bleedbox" not in codes(report)
    assert [i for i in report.issues if i.severity in ("error", "warning")] == []
    assert report.status == "pass"


def test_kdp_cover_wrong_size_still_errors(tmp_path: Path):
    wrong = make_pdf(tmp_path / "cover.pdf",
                     pages=[{"width_in": 17.0, "height_in": 11.25,
                             "bleed_box": True}])
    profile = load_profile("kdp-cover")
    profile.trim_width_in, profile.trim_height_in = 8.5, 11.0
    profile.page_count, profile.paper = 100, "white"
    report = check_pdf(wrong, profile)
    assert "kdp_cover_size_mismatch" in codes(report)
    assert report.status == "fail"


def test_kdp_cover_must_be_single_page(tmp_path: Path):
    two = make_pdf(tmp_path / "cover.pdf",
                   pages=[{"width_in": 17.4752, "height_in": 11.25,
                           "bleed_box": True}] * 2)
    profile = load_profile("kdp-cover")
    profile.trim_width_in, profile.trim_height_in = 8.5, 11.0
    profile.page_count, profile.paper = 100, "white"
    report = check_pdf(two, profile)
    assert "cover_not_single_page" in codes(report)
    assert report.status == "fail"


def test_spine_cli(capsys):
    assert main(["spine", "--pages", "300", "--paper", "cream",
                 "--trim", "6x9"]) == 0
    out = capsys.readouterr().out
    assert "0.75" in out and "13 x 9.25" in out
    assert main(["spine", "--pages", "300", "--paper", "nope"]) == 2


# Independent audit regression cases: invalid inputs, odd print count,
# square-book trim bounds, CLI non-finite thresholds and cover validation.
@pytest.mark.parametrize("pages", [1, 23, 829, 100.5, True, float("nan"),
                                  float("inf")])
def test_spine_rejects_invalid_counts(pages):
    with pytest.raises(ValueError):
        spine_width_in(pages)


@pytest.mark.parametrize("dimension", [-1, 0, float("nan"), float("inf")])
def test_cover_rejects_invalid_dimensions(dimension):
    with pytest.raises(ValueError):
        full_cover_size_in(dimension, 8.5, 100)
    with pytest.raises(ValueError):
        full_cover_size_in(8.5, dimension, 100)


def test_odd_count_uses_final_print_count():
    cover = full_cover_size_in(8.5, 8.5, 101)
    assert cover["requested_page_count"] == 101
    assert cover["page_count"] == 102
    assert cover["spine_width_in"] == pytest.approx(0.2297)
    assert cover["cover_width_in"] == pytest.approx(17.4797)
    assert spine_width_in(101) == pytest.approx(102 * 0.002252)
    assert not full_cover_size_in(6, 9, 78)["spine_text_allowed"]
    assert full_cover_size_in(6, 9, 79)["spine_text_allowed"]


@pytest.mark.parametrize("paper,maximum", [("white", 590), ("cream", 550),
    ("groundwood", 578), ("standard-color", 600), ("premium-color", 590)])
def test_square_trim_paper_bounds(paper, maximum):
    assert full_cover_size_in(8.5, 8.5, maximum, paper)["page_count"] == maximum
    with pytest.raises(ValueError):
        full_cover_size_in(8.5, 8.5, maximum + 1, paper)


def test_unavailable_paper_and_unknown_trim():
    with pytest.raises(ValueError):
        full_cover_size_in(8.27, 11.69, 100, "standard-color")
    with pytest.raises(ValueError):
        full_cover_size_in(6, 9, 50, "standard-color")
    assert not full_cover_size_in(7.25, 9.25, 100)[
        "page_count_limits_verified_for_trim"]


def test_spine_cli_rounding_and_invalid_count(capsys):
    import json
    assert main(["spine", "--trim", "8.5x8.5", "--pages", "101",
                 "--format", "json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["page_count"] == 102
    assert result["gutter_margin_in"] == 0.375
    assert main(["spine", "--trim", "8.5x8.5", "--pages", "591"]) == 2


@pytest.mark.parametrize("flag", ["--min-dpi", "--min-font-pt", "--min-line-pt"])
@pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
def test_nonfinite_cli_thresholds_rejected(flag, value, capsys):
    assert main(["check", flag + "=" + value, "not-needed.pdf"]) == 2
    assert "finite" in capsys.readouterr().err


def test_cover_profile_rejects_out_of_range_before_processing(capsys):
    assert main(["check", "--profile", "kdp-cover", "--trim", "8.5x8.5",
                 "--page-count", "591", "not-needed.pdf"]) == 2
    assert "page_count must be" in capsys.readouterr().err


def test_kdp_interior_paper_specific_minimum(tmp_path):
    pdf = make_pdf(tmp_path / "color.pdf",
                   pages=[{"width_in": 8.625, "height_in": 8.75}] * 24)
    profile = load_profile("kdp-paperback")
    profile.trim_width_in = profile.trim_height_in = 8.5
    profile.paper = "standard-color"
    assert "kdp_paperback_page_limit" in codes(check_pdf(pdf, profile))
    profile.paper = "white"
    assert "kdp_paperback_page_limit" not in codes(check_pdf(pdf, profile))


def test_kdp_interior_unavailable_color_option(tmp_path):
    pdf = make_pdf(tmp_path / "a4.pdf", pages=[{}] * 72)
    profile = load_profile("kdp-paperback")
    profile.trim_width_in, profile.trim_height_in = 8.27, 11.69
    profile.paper = "standard-color"
    assert "kdp_paperback_paper_unavailable" in codes(check_pdf(pdf, profile))
