"""Page checks (v0.5.0): crop marks, white border, blank runs,
single-sided coloring pattern.

KDP basis verified 2027-01-01: crop/trim/printer's marks prohibited
and blank limits 4 (beginning/middle) / 10 (end) --
https://kdp.amazon.com/en_US/help/topic/G202145060. The trim + 0.5 in
dimension pattern and single-sided pattern are heuristics.
"""

from __future__ import annotations

import json

from pdf_factory import make_pdf
from printguard.checker import check_pdf
from printguard.cli import main
from printguard.profiles import load_profile, profile_from_dict

# 8.5 x 11 trim + 0.125 in bleed on all sides, TrimBox inset.
ART = {"width_in": 8.75, "height_in": 11.25, "trim_inset_in": 0.125,
       "bleed_box": True, "rect_in": (1.0, 1.0, 6.5, 9.0)}
BLANK = {"width_in": 8.75, "height_in": 11.25, "trim_inset_in": 0.125,
         "bleed_box": True}

# Crop marks for a 9 x 11.5 in page whose trim (8.5 x 11) is inset
# 0.25 in: horizontal/vertical thin segments outside the trim at all
# four corners, aligned with the trim edges.
CROP_MARKS = (
    "0.5 w "
    "2 18 m 14 18 l S 18 2 m 18 14 l S "          # bottom-left
    "634 18 m 646 18 l S 630 2 m 630 14 l S "     # bottom-right
    "2 810 m 14 810 l S 18 814 m 18 826 l S "     # top-left
    "634 810 m 646 810 l S 630 814 m 630 826 l S"  # top-right
)


def check(tmp_path, pages, profile=None, name="book.pdf"):
    path = make_pdf(tmp_path / name, pages)
    return check_pdf(path, profile or load_profile("coloring-book"))


def issues(report, code):
    return [i for i in report.issues if i.code == code]


def test_crop_mark_lines_at_corners_flagged(tmp_path):
    page = {"width_in": 9.0, "height_in": 11.5, "trim_inset_in": 0.25,
            "bleed_box": True, "rect_in": (1.0, 1.0, 7.0, 9.5),
            "raw_content": CROP_MARKS}
    report = check(tmp_path, [page])
    found = issues(report, "crop_marks_detected")
    assert len(found) == 1
    assert found[0].details["pages"] == [1]
    assert len(found[0].details["corners_by_page"]["1"]) == 4
    assert found[0].details["source_checked"] == "2027-01-01"
    assert report.page_checks["crop_mark_pages"] == [1]
    # TrimBox present and correct: no dimension-pattern warning.
    assert not issues(report, "crop_marks_suspected_dimension")


def test_crop_marks_grouped_in_one_path_flagged(tmp_path):
    grouped = CROP_MARKS.replace(" l S", " l").replace("0.5 w ", "0.5 w ")
    page = {"width_in": 9.0, "height_in": 11.5, "trim_inset_in": 0.25,
            "rect_in": (1.0, 1.0, 7.0, 9.5),
            "raw_content": grouped + " S"}
    report = check(tmp_path, [page])
    assert issues(report, "crop_marks_detected")


def test_normal_art_not_flagged_as_crop_marks(tmp_path):
    page = dict(ART, rect_in=(0.5, 0.5, 7.75, 10.25), rect_paint="S",
                raw_content="1 w 72 72 m 94 72 l S 72 72 m 72 94 l S")
    report = check(tmp_path, [page])
    assert not issues(report, "crop_marks_detected")
    assert report.pages[0]["page_checks"]["crop_marks"]["detected"] is False


def test_canva_crop_mark_export_size_flagged(tmp_path):
    # No TrimBox; page is trim + 0.5 in in both dimensions.
    page = {"width_in": 9.0, "height_in": 11.5,
            "rect_in": (1.0, 1.0, 7.0, 9.5),
            "raw_content": CROP_MARKS}
    report = check(tmp_path, [page])
    dim = issues(report, "crop_marks_suspected_dimension")
    assert len(dim) == 1
    assert dim[0].severity == "warning"
    assert dim[0].details["rule_basis"] == "heuristic"
    assert dim[0].details["pages"][0]["excess_width_in"] == 0.5
    assert dim[0].details["pages"][0]["excess_height_in"] == 0.5
    # Marks are also found against the assumed centred trim.
    assert issues(report, "crop_marks_detected")


def test_white_frame_flagged_with_mm_per_edge(tmp_path):
    page = dict(ART, rect_in=(0.5, 0.5, 7.75, 10.25))
    report = check(tmp_path, [page, page])
    found = issues(report, "white_border_suspected")
    assert len(found) == 1  # aggregated, not one per page
    assert found[0].details["pages"] == [1, 2]
    gaps = found[0].details["gap_to_bleed_edge_mm_by_page"]["1"]
    assert gaps == {"bottom": 12.7, "left": 12.7,
                    "right": 12.7, "top": 12.7}


def test_full_bleed_art_not_flagged_white_border(tmp_path):
    page = dict(ART, rect_in=(0.0, 0.0, 8.75, 11.25))
    report = check(tmp_path, [page])
    assert not issues(report, "white_border_suspected")


def test_text_page_not_flagged_white_border(tmp_path):
    page = dict(BLANK, font="widths", text="A chapter of prose here",
                text_at_in=(1.0, 10.0))
    report = check(tmp_path, [page])
    assert not issues(report, "white_border_suspected")


def test_blank_run_middle_over_limit(tmp_path):
    report = check(tmp_path, [ART] + [BLANK] * 5 + [ART])
    found = issues(report, "too_many_consecutive_blank_pages")
    assert len(found) == 1
    assert found[0].severity == "warning"  # generic coloring profile
    assert found[0].details["run"] == {
        "start": 2, "end": 6, "length": 5, "position": "middle",
        "limit": 4, "exceeds_limit": True}
    assert report.page_checks["blank_pages"] == [2, 3, 4, 5, 6]
    assert report.page_checks["max_consecutive_blank"] == 5
    assert issues(report, "blank_pages_summary")


def test_blank_run_beginning_and_end_limits(tmp_path):
    report = check(tmp_path, [BLANK] * 5 + [ART] + [BLANK] * 10)
    found = issues(report, "too_many_consecutive_blank_pages")
    # Beginning run of 5 exceeds 4; end run of 10 is exactly allowed.
    assert len(found) == 1
    assert found[0].details["run"]["position"] == "beginning"

    report = check(tmp_path, [ART] + [BLANK] * 11, name="end.pdf")
    found = issues(report, "too_many_consecutive_blank_pages")
    assert len(found) == 1
    assert found[0].details["run"]["position"] == "end"
    assert found[0].details["run"]["limit"] == 10


def test_blank_run_is_error_on_kdp_profile(tmp_path):
    prof = load_profile("kdp-paperback")
    prof.trim_width_in, prof.trim_height_in = 8.5, 11.0
    art = {"width_in": 8.625, "height_in": 11.25,
           "rect_in": (1.0, 1.0, 6.0, 9.0)}
    blank = {"width_in": 8.625, "height_in": 11.25}
    report = check(tmp_path, [art] + [blank] * 5 + [art], prof)
    found = issues(report, "too_many_consecutive_blank_pages")
    assert len(found) == 1
    assert found[0].severity == "error"
    assert found[0].details["rule_basis"] == "kdp_rule_verified"


def test_invisible_whitespace_and_white_pages_are_blank(tmp_path):
    pages = [
        dict(BLANK, font="widths", text="   ", text_at_in=(1.0, 10.0)),
        dict(BLANK, raw_content="1 g 0 0 630 810 re f"),
        dict(BLANK, font="widths", text="12", text_at_in=(4.0, 0.6),
             font_size=10),
        ART,
    ]
    report = check(tmp_path, pages)
    details = [p["page_checks"] for p in report.pages]
    assert [d["blank"] for d in details] == [True, True, True, False]
    assert details[0]["whitespace_only_elements"] == 1
    assert "blank_note" in details[0]
    assert details[1]["white_painted_elements"] == 1
    assert details[2]["blank_reason"] == "tiny_content_only"


def test_single_sided_pattern_passes(tmp_path):
    prof = load_profile("coloring-book")
    prof.single_sided = True
    report = check(tmp_path, [ART, BLANK, ART, BLANK], prof)
    assert not issues(report, "single_sided_pattern_break")
    ok = issues(report, "single_sided_pattern_ok")
    assert len(ok) == 1
    assert ok[0].details["art_pages"] == [1, 3]
    assert "not a KDP rule" in ok[0].message


def test_single_sided_pattern_break(tmp_path):
    prof = load_profile("coloring-book")
    prof.single_sided = True
    report = check(tmp_path, [ART, ART, ART, BLANK], prof)
    found = issues(report, "single_sided_pattern_break")
    assert len(found) == 1
    assert found[0].details["breaks"] == [{"leaf_pages": [1, 2]}]


def test_single_sided_start_page_skips_front_matter(tmp_path):
    prof = load_profile("coloring-book")
    prof.single_sided = True
    prof.single_sided_start_page = 3
    report = check(tmp_path, [ART, ART, ART, BLANK, ART, BLANK], prof)
    assert not issues(report, "single_sided_pattern_break")
    assert issues(report, "single_sided_pattern_ok")


def test_page_checks_off_by_default_for_generic(tmp_path):
    report = check(tmp_path, [BLANK] * 6, load_profile("generic"))
    assert report.page_checks == {"enabled": False}
    assert not issues(report, "too_many_consecutive_blank_pages")
    assert "page_checks" not in report.pages[0]


def test_cli_flags_and_json(tmp_path, capsys):
    path = make_pdf(tmp_path / "book.pdf", [ART, ART, ART, BLANK])
    code = main(["check", "--profile", "coloring-book",
                 "--single-sided", "--format", "json", str(path)])
    assert code == 0  # warnings only
    payload = json.loads(capsys.readouterr().out)
    summary = payload["files"][0]["page_checks"]
    assert summary["single_sided_pattern"]["breaks"] == [
        {"leaf_pages": [1, 2]}]
    assert summary["blank_pages"] == [4]
    assert payload["files"][0]["pages"][0]["page_checks"]["art"] is True

    code = main(["check", "--profile", "coloring-book",
                 "--no-blank-pages", "--no-crop-marks",
                 "--no-white-border", "--format", "json", str(path)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["files"][0]["page_checks"] == {"enabled": False}


def test_custom_profile_page_check_fields():
    prof = profile_from_dict({
        "name": "x", "crop_mark_check": True, "blank_page_check": True,
        "white_border_check": True, "single_sided": True,
        "single_sided_start_page": 5})
    assert prof.single_sided_start_page == 5
    for bad in ({"single_sided": "yes"},
                {"single_sided_start_page": 0},
                {"crop_mark_check": 1}):
        try:
            profile_from_dict(bad)
        except Exception:
            pass
        else:  # pragma: no cover
            raise AssertionError(bad)
