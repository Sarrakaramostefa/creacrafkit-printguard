"""KDP hardcover + IngramSpark profiles (v0.8.0).

Rule basis verified 2027-01-01 against official help pages:
- KDP Hardcover: 75-550 pages, five trim sizes (exact list not in
  the retrieved official text, so not encoded), case laminate.
- KDP Create a Hardcover Cover: single PDF, 0.51 in wrap, 0.4 in
  hinge, barcode 2 x 1.2 in; no spine factor/total formula published.
- IngramSpark Interior/Cover File Creation: 0.125 in bleed (3 edges
  interior, 4 sides paperback cover, 0.625 in hardcover wrap),
  0.5 in recommended interior margins, fonts embedded, no crop
  marks, final page blank, CMYK/spot conversion, spine text >= 48
  pages (paperback); no spine formula published.
"""

from __future__ import annotations

import pytest

from pdf_factory import make_pdf
from printguard.checker import check_pdf
from printguard.cli import main
from printguard.ingramspark import (
    BLEED_IN as INGRAM_BLEED,
    MARGIN_IN as INGRAM_MARGIN,
    MIN_PAGES as INGRAM_MIN,
    SPINE_TEXT_MIN_PAGES as INGRAM_SPINE_MIN,
)
from printguard.kdp import (
    HARDCOVER_HINGE_IN,
    HARDCOVER_MAX_PAGES,
    HARDCOVER_MIN_PAGES,
    HARDCOVER_WRAP_IN,
)
from printguard.profiles import (
    BUILTIN_PROFILES,
    ProfileError,
    load_profile,
    profile_from_dict,
)

# 6 x 9 trim with 3-edge bleed page size.
PAGE = {"width_in": 6.125, "height_in": 9.25, "bleed_box": True}
ART = dict(PAGE, rect_in=(1.0, 1.0, 4.0, 7.0))


def codes(report):
    return {i.code for i in report.issues}


def issue(report, code):
    return next(i for i in report.issues if i.code == code)


def profile(name, trim=(6.0, 9.0)):
    p = load_profile(name)
    if trim:
        p.trim_width_in, p.trim_height_in = trim
    return p


def test_constants_and_profile_listing(capsys):
    assert (HARDCOVER_MIN_PAGES, HARDCOVER_MAX_PAGES) == (75, 550)
    assert HARDCOVER_WRAP_IN == 0.51 and HARDCOVER_HINGE_IN == 0.4
    assert INGRAM_BLEED == 0.125 and INGRAM_MARGIN == 0.5
    assert INGRAM_MIN == 18 and INGRAM_SPINE_MIN == 48
    for name in ("kdp-hardcover", "kdp-hardcover-cover",
                 "ingramspark", "ingramspark-cover"):
        assert name in BUILTIN_PROFILES
        assert BUILTIN_PROFILES[name].source_checked == "2027-01-01"
    assert main(["profiles"]) == 0
    out = capsys.readouterr().out
    for name in ("kdp-hardcover:", "ingramspark:", "ingramspark-cover:"):
        assert name in out


def test_hardcover_page_limits_and_bleed_trim(tmp_path):
    short = make_pdf(tmp_path / "short.pdf", pages=[dict(ART)] * 74)
    report = check_pdf(short, profile("kdp-hardcover"))
    assert "too_few_pages" in codes(report)
    assert issue(report, "too_few_pages").details["min_pages"] == 75

    ok = make_pdf(tmp_path / "ok.pdf", pages=[dict(ART)] * 76)
    report = check_pdf(ok, profile("kdp-hardcover"))
    assert "too_few_pages" not in codes(report)
    assert "too_many_pages_provider" not in codes(report)
    assert "trim_size_mismatch" not in codes(report)
    assert report.pages[0]["inferred_trim_in"]["width_in"] == 6.0
    assert "kdp_margins" in codes(report)
    detail = report.pages[0]["content_geometry"]
    assert detail["rule_basis"] == "kdp"
    assert detail["gutter_margin_mm"] == pytest.approx(9.53, abs=0.01)

    odd = make_pdf(tmp_path / "odd.pdf", pages=[dict(ART)] * 75)
    report = check_pdf(odd, profile("kdp-hardcover"))
    assert "odd_page_count" in codes(report)

    p = profile("kdp-hardcover")
    p.content_geometry = p.color_check = False
    p.crop_mark_check = p.blank_page_check = False
    p.white_border_check = False
    long = make_pdf(tmp_path / "long.pdf", pages=[dict(PAGE)] * 552)
    report = check_pdf(long, p)
    found = issue(report, "too_many_pages_provider")
    assert found.severity == "error"
    assert found.details["provider_max_pages"] == 550


def test_hardcover_cover_verified_subset(tmp_path):
    cover = make_pdf(tmp_path / "cover.pdf",
                     pages=[{"width_in": 13.5, "height_in": 10.0}])
    p = profile("kdp-hardcover-cover", trim=None)
    p.spine_text, p.page_count = True, 100
    report = check_pdf(cover, p)
    assert "cover_not_single_page" not in codes(report)
    found = issue(report, "cover_size_not_verified")
    assert found.severity == "info"
    assert found.details["wrap_in"] == 0.51
    assert "kdp_hardcover_spine_text_not_verified" in codes(report)
    # No invented exact-size verdict.
    assert "kdp_cover_size_mismatch" not in codes(report)

    two = make_pdf(tmp_path / "two.pdf",
                   pages=[{"width_in": 13.5, "height_in": 10.0}] * 2)
    report = check_pdf(two, profile("kdp-hardcover-cover", trim=None))
    assert issue(report, "cover_not_single_page").severity == "error"


def test_ingramspark_interior_rules(tmp_path):
    short = make_pdf(tmp_path / "short.pdf", pages=[dict(ART)] * 16)
    report = check_pdf(short, profile("ingramspark"))
    assert issue(report, "too_few_pages").details["min_pages"] == 18

    pages = [dict(ART)] * 17 + [dict(PAGE)]  # final page blank
    ok = make_pdf(tmp_path / "ok.pdf", pages=pages)
    report = check_pdf(ok, profile("ingramspark"))
    assert "too_few_pages" not in codes(report)
    assert "trim_size_mismatch" not in codes(report)
    assert "ingramspark_margins" in codes(report)
    assert "ingramspark_final_page_blank" in codes(report)
    detail = report.pages[0]["content_geometry"]
    assert detail["rule_basis"] == "ingramspark"
    assert detail["safe_margin_mm"] == pytest.approx(12.7, abs=0.01)
    assert detail["gutter_margin_mm"] == pytest.approx(12.7, abs=0.01)
    assert detail["source_url"].startswith(
        "https://help.ingramspark.com/")

    not_blank = make_pdf(tmp_path / "nb.pdf", pages=[dict(ART)] * 18)
    report = check_pdf(not_blank, profile("ingramspark"))
    found = issue(report, "ingramspark_final_page_not_blank")
    assert found.severity == "warning" and found.page == 18

    odd = make_pdf(tmp_path / "odd.pdf", pages=[dict(ART)] * 19)
    report = check_pdf(odd, profile("ingramspark"))
    assert "divisible" in issue(report, "odd_page_count").message


def test_ingramspark_margin_geometry_warns_inside_half_inch(tmp_path):
    # Text 0.3 in from the gutter trim edge: inside the recommended
    # 0.5 in margin (page is bleed-inclusive; gutter edge is flush
    # on odd pages, so x=0.3 in is 0.3 in from trim).
    page = dict(PAGE, font="embedded", font_size=12,
                text_at_in=(0.3, 5.0))
    pdf = make_pdf(tmp_path / "m.pdf", pages=[page] + [dict(ART)] * 17)
    report = check_pdf(pdf, profile("ingramspark"))
    assert "content_in_gutter_margin" in codes(report)


def test_ingramspark_color_cmyk_expectation(tmp_path):
    rgb = make_pdf(tmp_path / "rgb.pdf", pages=[
        dict(ART, raw_content="1 0 0 rg 72 72 100 100 re f\n")]
        + [dict(ART)] * 16 + [dict(PAGE)])
    report = check_pdf(rgb, profile("ingramspark"))
    found = issue(report, "rgb_content_in_print_profile")
    assert found.severity == "warning"
    assert found.details["rule_basis"] == "ingramspark"
    assert report.color["rule_basis"] == "ingramspark"
    # No KDP 7pt/0.75pt thresholds presented as IngramSpark rules.
    assert report.color["small_text"]["threshold_pt"] is None
    assert report.color["thin_lines"]["threshold_pt"] is None

    cmyk = make_pdf(tmp_path / "cmyk.pdf", pages=[
        dict(ART, raw_content="0 1 1 0 k 72 72 100 100 re f\n")]
        + [dict(ART)] * 16 + [dict(PAGE)])
    report = check_pdf(cmyk, profile("ingramspark"))
    assert "rgb_content_in_print_profile" not in codes(report)


def test_ingramspark_cover_subset_and_spine_text(tmp_path):
    cover = make_pdf(tmp_path / "cover.pdf", pages=[
        {"width_in": 12.75, "height_in": 9.25, "bleed_box": True,
         "trim_inset_in": 0.125}])
    p = profile("ingramspark-cover", trim=None)
    p.spine_text, p.page_count = True, 40
    report = check_pdf(cover, p)
    assert issue(report,
                 "ingramspark_spine_text_not_allowed").severity == "error"
    assert "cover_size_not_verified" in codes(report)
    assert "cover_not_single_page" not in codes(report)

    p.page_count = 48
    report = check_pdf(cover, p)
    assert "ingramspark_spine_text_not_allowed" not in codes(report)

    two = make_pdf(tmp_path / "two.pdf", pages=[
        {"width_in": 12.75, "height_in": 9.25}] * 2)
    report = check_pdf(two, profile("ingramspark-cover", trim=None))
    assert "cover_not_single_page" in codes(report)


def test_spine_binding_guard(capsys):
    assert main(["spine", "--pages", "100", "--binding",
                 "hardcover"]) == 2
    assert "will not invent" in capsys.readouterr().err
    assert main(["spine", "--pages", "100", "--binding",
                 "ingramspark"]) == 2
    assert "template generator" in capsys.readouterr().err
    assert main(["spine", "--pages", "100"]) == 0
    assert "Spine:" in capsys.readouterr().out


def test_custom_profile_provider_fields():
    p = profile_from_dict({"name": "x", "provider": "ingramspark",
                           "provider_max_pages": 900, "min_pages": 18})
    assert p.provider_max_pages == 900
    with pytest.raises(ProfileError):
        profile_from_dict({"provider": "lulu"})
    with pytest.raises(ProfileError):
        profile_from_dict({"provider_max_pages": 0})
    with pytest.raises(ProfileError):
        profile_from_dict({"provider_max_pages": True})


def test_hardcover_paper_and_trim_eligibility(tmp_path):
    path = make_pdf(tmp_path / "hc.pdf", pages=[dict(ART)] * 76)
    p = profile("kdp-hardcover", trim=(8.5, 8.5))
    p.paper = "standard-color"
    result = check_pdf(path, p)
    assert "kdp_hardcover_trim_unavailable" in codes(result)
    assert "kdp_hardcover_paper_unavailable" in codes(result)
    p = profile("kdp-hardcover")
    p.paper = "premium-color"
    result = check_pdf(path, p)
    assert "kdp_hardcover_trim_unavailable" not in codes(result)
    assert "kdp_hardcover_paper_unavailable" not in codes(result)
