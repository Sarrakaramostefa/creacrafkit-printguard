"""Content-geometry checks (v0.4.0): content vs trim/safe/gutter.

Test pages are 8.75 x 11.25 in with the TrimBox inset 0.125 in on every
side, so trim spans x 0.125..8.625 in, y 0.125..11.125 in. The generic
profile with geometry enabled uses heuristic margins: 0.375 in
(9.525 mm) safe and gutter. Odd pages: gutter on the left.
"""

import json
from pathlib import Path

import pytest

from pdf_factory import make_pdf
from printguard import geometry as geometry_mod
from printguard.checker import check_pdf
from printguard.cli import main
from printguard.profiles import load_profile
from printguard.report import render_json

PAGE = {"width_in": 8.75, "height_in": 11.25,
        "trim_inset_in": 0.125, "bleed_box": True}
GEOMETRY_CODES = {"content_crosses_trim", "content_too_close_to_trim",
                  "content_in_gutter_margin",
                  "content_geometry_unreadable",
                  "content_geometry_resource_limit"}


def profile():
    p = load_profile("generic")
    p.trim_width_in, p.trim_height_in = 8.5, 11.0
    p.bleed_in = 0.125
    p.content_geometry = True
    return p


def check(tmp_path, pages, prof=None, name="book.pdf"):
    pdf = make_pdf(tmp_path / name, pages=pages)
    return check_pdf(pdf, prof or profile())


def issues(report, code):
    return [i for i in report.issues if i.code == code]


def geometry(report, page=1):
    return report.pages[page - 1]["content_geometry"]


def test_safe_page_passes_with_measured_distances(tmp_path):
    report = check(tmp_path, [dict(
        PAGE, font="widths", text="Hello", text_at_in=(1.125, 10.0),
        rect_in=(2.0, 2.0, 3.0, 3.0),
        image_px=(1000, 1000), image_at_in=(2.0, 6.0),
        image_display_in=(1.0, 1.0))])
    assert not [i for i in report.issues if i.code in GEOMETRY_CODES]
    detail = geometry(report)
    assert detail["status"] == "ok"
    assert detail["rule_basis"] == "heuristic"
    assert detail["gutter_side"] == "left"
    assert detail["element_counts"] == {"text": 1, "image": 1, "path": 1}
    # Live content left edge is the text at 1.125 in: 1 in from trim.
    distances = detail["live_content_bbox"]["distances_to_trim_mm"]
    assert distances["left"] == pytest.approx(25.4, abs=0.1)
    assert detail["safe_margin_mm"] == pytest.approx(9.53, abs=0.1)
    assert detail["gutter_margin_mm"] == pytest.approx(9.53, abs=0.1)


def test_text_in_gutter_flagged_with_page_and_mm(tmp_path):
    report = check(tmp_path, [
        dict(PAGE),
        dict(PAGE, font="widths", text="Hi", font_size=12,
             text_at_in=(0.225, 5.0)),  # even page: left is outside
        dict(PAGE, font="widths", text="Hi", font_size=12,
             text_at_in=(0.225, 5.0)),  # odd page: left is gutter
    ])
    gutter = issues(report, "content_in_gutter_margin")
    assert [i.page for i in gutter] == [3]
    assert gutter[0].severity == "warning"
    assert gutter[0].details["nearest_mm"] == pytest.approx(2.54, abs=0.1)
    assert gutter[0].details["required_mm"] == pytest.approx(9.53, abs=0.1)
    assert "2.5 mm" in gutter[0].message
    # Same position on the even page is an outside-margin finding.
    close = issues(report, "content_too_close_to_trim")
    assert [i.page for i in close] == [2]
    assert geometry(report, 2)["gutter_side"] == "right"


def test_rect_in_even_page_gutter_flagged(tmp_path):
    report = check(tmp_path, [dict(PAGE),
                              dict(PAGE, rect_in=(8.225, 2.0, 0.3, 2.0))])
    gutter = issues(report, "content_in_gutter_margin")
    assert [i.page for i in gutter] == [2]
    assert gutter[0].details["nearest_mm"] == pytest.approx(2.54, abs=0.1)


def test_partial_bleed_crossing_flagged(tmp_path):
    # Rect crosses the right trim edge (8.625) by 0.05 in but stops
    # short of the bleed edge (8.75).
    report = check(tmp_path, [dict(PAGE, rect_in=(8.525, 2.0, 0.15, 2.0))])
    crosses = issues(report, "content_crosses_trim")
    assert len(crosses) == 1
    assert crosses[0].severity == "warning"
    assert crosses[0].page == 1
    assert crosses[0].details["edges"] == ["right"]


def test_full_bleed_background_is_info_not_error(tmp_path):
    report = check(tmp_path, [dict(PAGE, rect_in=(0.0, 0.0, 8.75, 11.25))])
    assert not [i for i in report.issues if i.code in GEOMETRY_CODES]
    info = issues(report, "content_full_bleed_background")
    assert len(info) == 1 and info[0].severity == "info"
    assert info[0].details["pages"] == [1]
    assert geometry(report)["full_bleed_background"] is True
    assert report.status == "pass"


def test_clean_bleed_image_not_flagged(tmp_path):
    # Image reaches the right bleed edge exactly; other edges are safe.
    report = check(tmp_path, [dict(
        PAGE, image_px=(1000, 1000), image_at_in=(7.625, 2.0),
        image_display_in=(1.125, 2.0))])
    assert not [i for i in report.issues if i.code in GEOMETRY_CODES]
    assert geometry(report)["clean_bleed_elements"] == 1


def test_image_near_top_edge_flagged(tmp_path):
    report = check(tmp_path, [dict(
        PAGE, image_px=(1000, 1000), image_at_in=(2.0, 10.025),
        image_display_in=(1.0, 1.0))])
    close = issues(report, "content_too_close_to_trim")
    assert len(close) == 1
    assert close[0].details["nearest_mm"] == pytest.approx(2.54, abs=0.1)
    assert close[0].details["elements"][0]["kind"] == "image"
    assert close[0].details["elements"][0]["edge"] == "top"


def test_text_crossing_trim_is_error(tmp_path):
    report = check(tmp_path, [dict(
        PAGE, font="widths", text="PrintGuard", font_size=24,
        text_at_in=(8.5, 5.0))])
    crosses = issues(report, "content_crosses_trim")
    assert len(crosses) == 1
    assert crosses[0].severity == "error"
    assert report.status == "fail"


def test_text_width_from_font_widths_is_exact(tmp_path):
    # 4 glyphs x 500/1000 em at 12 pt = 24 pt = 1/3 in wide.
    report = check(tmp_path, [dict(
        PAGE, font="widths", text="AAAA", font_size=12,
        text_at_in=(1.125, 5.0))])
    detail = geometry(report)
    assert detail["text_width_approximate"] is False
    distances = detail["live_content_bbox"]["distances_to_trim_mm"]
    assert distances["left"] == pytest.approx(25.4, abs=0.1)
    assert distances["right"] == pytest.approx(
        (8.625 - 1.125 - 1 / 3) * 25.4, abs=0.1)


def test_tj_and_tm_positioning(tmp_path):
    # Tm at x=81 pt (1.125 in); TJ adjustment -1000 adds 1 em:
    # width = (4 x 0.5 + 1) em x 12 pt = 36 pt.
    report = check(tmp_path, [dict(
        PAGE, font="widths", text="",
        raw_content="BT /F1 12 Tf 1 0 0 1 81 360 Tm "
                    "[(AA) -1000 (AA)] TJ ET\n")])
    detail = geometry(report)
    assert detail["element_counts"]["text"] == 1
    distances = detail["live_content_bbox"]["distances_to_trim_mm"]
    assert distances["left"] == pytest.approx(25.4, abs=0.1)
    assert distances["right"] == pytest.approx(
        (8.625 * 72 - 81 - 36) / 72 * 25.4, abs=0.1)


def test_invisible_and_whitespace_text_measured(tmp_path):
    report = check(tmp_path, [dict(
        PAGE, font="widths", text="",
        raw_content="BT /F1 12 Tf 3 Tr 16.2 360 Td (Hi) Tj ET\n")])
    gutter = issues(report, "content_in_gutter_margin")
    assert len(gutter) == 1
    assert gutter[0].details["elements"][0]["invisible"] is True

    report = check(tmp_path, [dict(
        PAGE, font="widths", text="   ", font_size=12,
        text_at_in=(0.225, 5.0))], name="spaces.pdf")
    gutter = issues(report, "content_in_gutter_margin")
    assert len(gutter) == 1
    assert gutter[0].details["elements"][0]["whitespace_only"] is True


def test_path_curve_and_form_xobject_measured(tmp_path):
    report = check(tmp_path, [dict(
        PAGE, raw_content="72 72 m 72 720 540 720 540 72 c S\n")])
    detail = geometry(report)
    assert detail["element_counts"]["path"] == 1
    assert not [i for i in report.issues if i.code in GEOMETRY_CODES]

    report = check(tmp_path, [dict(
        PAGE, form_content="16.2 144 72 72 re f\n")], name="form.pdf")
    gutter = issues(report, "content_in_gutter_margin")
    assert len(gutter) == 1
    assert gutter[0].details["nearest_mm"] == pytest.approx(2.54, abs=0.1)


def test_rotated_page_gutter_mapping(tmp_path):
    # /Rotate 90: the unrotated bottom edge becomes the display left
    # (gutter on an odd page).
    report = check(tmp_path, [dict(
        PAGE, rotation=90, rect_in=(2.0, 0.225, 2.0, 1.0))])
    gutter = issues(report, "content_in_gutter_margin")
    assert len(gutter) == 1
    assert gutter[0].details["nearest_mm"] == pytest.approx(2.54, abs=0.1)


def test_user_unit_scales_distances(tmp_path):
    report = check(tmp_path, [dict(
        PAGE, user_unit=2.0, rect_in=(0.225, 2.0, 1.0, 1.0))])
    gutter = issues(report, "content_in_gutter_margin")
    assert len(gutter) == 1
    # 0.1 in of user space at UserUnit 2 is 0.2 physical inches.
    assert gutter[0].details["nearest_mm"] == pytest.approx(5.08, abs=0.1)


def test_malformed_content_stream_warns_not_crashes():
    class BrokenPage:
        def get_contents(self):
            raise ValueError("boom")

    detail, found = geometry_mod.analyze_page_geometry(
        BrokenPage(), None, 1, trim_box=(0, 0, 612, 792),
        trim_source="trim_box", extent_box=(0, 0, 612, 792), rotation=0,
        user_unit=1.0, safe_margin_in=0.375, gutter_margin_in=0.375,
        bleed_in=0.125, bleed_edges={"left", "right", "top", "bottom"},
        rule_basis="heuristic")
    assert detail["status"] == "unreadable"
    assert [f[0] for f in found] == ["content_geometry_unreadable"]
    assert found[0][1] == "warning"


def test_resource_limit_reported_not_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(geometry_mod, "MAX_GEOMETRY_OPERATORS_PER_PAGE", 10)
    raw = "".join(f"{72 + i} 144 36 36 re f\n" for i in range(50))
    report = check(tmp_path, [dict(PAGE, raw_content=raw)])
    limited = issues(report, "content_geometry_resource_limit")
    assert len(limited) == 1 and limited[0].severity == "warning"
    assert geometry(report)["status"] == "resource_limit"


def test_kdp_paperback_geometry_on_by_default(tmp_path):
    pages = [{"width_in": 8.625, "height_in": 11.25, "font": "widths",
              "text": "Hi", "font_size": 12, "text_at_in": (0.1, 5.0)}]
    pages += [{"width_in": 8.625, "height_in": 11.25}] * 23
    prof = load_profile("kdp-paperback")
    prof.trim_width_in, prof.trim_height_in = 8.5, 11.0
    report = check(tmp_path, pages, prof)
    detail = geometry(report)
    assert detail["rule_basis"] == "kdp"
    assert detail["trim_source"] == "inferred_kdp_bleed"
    assert detail["source_checked"] == "2027-01-01"
    assert "kdp.amazon.com" in detail["source_url"]
    gutter = issues(report, "content_in_gutter_margin")
    assert [i.page for i in gutter] == [1]
    assert gutter[0].details["nearest_mm"] == pytest.approx(2.54, abs=0.1)
    assert gutter[0].details["required_mm"] == pytest.approx(9.53, abs=0.1)
    margins = issues(report, "kdp_margins")[0]
    assert "measured per page" in margins.message
    assert geometry(report, 2)["gutter_side"] == "right"


def test_geometry_off_by_default_for_generic(tmp_path):
    pdf = make_pdf(tmp_path / "book.pdf",
                   pages=[dict(PAGE, rect_in=(0.225, 2.0, 1.0, 1.0))])
    report = check_pdf(pdf, load_profile("generic"))
    assert "content_geometry" not in report.pages[0]
    assert not [i for i in report.issues if i.code in GEOMETRY_CODES]


def test_cli_flags(tmp_path, capsys):
    pdf = make_pdf(tmp_path / "book.pdf",
                   pages=[dict(PAGE, rect_in=(0.225, 2.0, 1.0, 1.0))])
    assert main(["check", "--content-geometry", str(pdf)]) == 0
    assert "content_in_gutter_margin" in capsys.readouterr().out
    assert main(["check", str(pdf)]) == 0
    assert "content_in_gutter_margin" not in capsys.readouterr().out
    assert main(["check", "--profile", "kdp-paperback",
                 "--no-content-geometry", str(pdf)]) == 1  # too few pages
    assert "content_in_gutter_margin" not in capsys.readouterr().out


def test_json_report_includes_geometry(tmp_path):
    report = check(tmp_path, [dict(PAGE, rect_in=(0.225, 2.0, 1.0, 1.0))])
    payload = json.loads(render_json([report], profile()))
    detail = payload["files"][0]["pages"][0]["content_geometry"]
    assert detail["gutter_side"] == "left"
    assert detail["live_content_bbox"]["distances_to_trim_mm"]["left"] \
        == pytest.approx(2.54, abs=0.1)


def test_custom_profile_geometry_fields(tmp_path):
    cfg = tmp_path / "profile.json"
    cfg.write_text(json.dumps({
        "name": "custom-geo", "trim_width_in": 8.5, "trim_height_in": 11.0,
        "bleed_in": 0.125, "content_geometry": True,
        "safe_margin_in": 0.5, "gutter_margin_in": 0.75}))
    prof = load_profile(str(cfg))
    report = check(tmp_path, [dict(PAGE, rect_in=(0.625, 2.0, 1.0, 1.0))],
                   prof)
    detail = geometry(report)
    assert detail["rule_basis"] == "custom"
    assert detail["gutter_margin_mm"] == pytest.approx(19.05, abs=0.1)
    # 0.5 in from trim is inside the custom 0.75 in gutter.
    assert len(issues(report, "content_in_gutter_margin")) == 1
