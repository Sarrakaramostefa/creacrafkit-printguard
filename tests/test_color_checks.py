"""Color-space inventory, small-text and thin-line checks (v0.6.0).

All PDFs are generated programmatically; no binary fixtures.
"""

from __future__ import annotations

import json
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

from printguard.checker import check_pdf
from printguard.cli import main
from printguard.profiles import load_profile, profile_from_dict

from pdf_factory import make_pdf

PAGE = {"width_in": 8.5, "height_in": 11.0, "bleed_box": True}


def codes(report):
    return [issue.code for issue in report.issues]


def issue(report, code):
    return next(i for i in report.issues if i.code == code)


def coloring(tmp_path, pages, name="book.pdf"):
    path = make_pdf(tmp_path / name, pages)
    return check_pdf(path, load_profile("coloring-book"))


def test_rgb_rect_and_text_flagged_in_coloring_profile(tmp_path):
    report = coloring(tmp_path, [dict(
        PAGE, font="embedded", font_size=12,
        raw_content="1 0 0 rg 72 72 144 144 re f\n")])
    assert report.color["enabled"] is True
    rgb = report.color["families"]["device_rgb"]
    assert rgb["count"] == 1 and rgb["pages"] == [1]
    assert rgb["sources"] == {"fill": 1}
    found = issue(report, "rgb_content_in_print_profile")
    assert found.severity == "warning"
    assert found.details["rule_basis"] == "heuristic"
    assert "not a provider rule" in found.message


def test_cmyk_and_gray_not_flagged_as_rgb(tmp_path):
    report = coloring(tmp_path, [dict(
        PAGE,
        raw_content=("0 1 1 0 k 72 72 144 144 re f\n"
                     "0 g 72 300 144 144 re f\n"))])
    assert set(report.color["families"]) == {"device_cmyk", "device_gray"}
    assert "rgb_content_in_print_profile" not in codes(report)
    assert "mixed_rgb_cmyk" not in codes(report)
    # No OutputIntent + CMYK content -> info, not a defect claim.
    found = issue(report, "icc_output_intent_missing")
    assert found.severity == "info"


def test_mixed_rgb_cmyk(tmp_path):
    report = coloring(tmp_path, [
        dict(PAGE, raw_content="1 0 0 rg 72 72 100 100 re f\n"),
        dict(PAGE, raw_content="0 1 1 0 k 72 72 100 100 re f\n"),
    ])
    assert report.color["mixed_rgb_cmyk"] is True
    assert report.color["rgb_pages"] == [1]
    assert report.color["cmyk_pages"] == [2]
    assert issue(report, "mixed_rgb_cmyk").severity == "warning"


def test_rgb_image_and_cmyk_image(tmp_path):
    rgb = coloring(tmp_path, [dict(PAGE, image_px=(300, 300))],
                   name="rgb.pdf")
    assert rgb.color["families"]["device_rgb"]["sources"] == {"image": 1}
    cmyk = coloring(tmp_path, [dict(
        PAGE, image_px=(300, 300), image_color_space="/DeviceCMYK")],
        name="cmyk.pdf")
    assert "device_cmyk" in cmyk.color["families"]
    assert "rgb_content_in_print_profile" not in codes(cmyk)


def test_unplaced_image_counted(tmp_path):
    report = coloring(tmp_path, [dict(
        PAGE, image_px=(10, 10), place_image=False)])
    entry = report.color["families"]["device_rgb"]
    assert entry["sources"] == {"image_unplaced": 1}


def test_named_separation_spot_color(tmp_path):
    report = coloring(tmp_path, [dict(
        PAGE,
        color_spaces={"/CS1": ["/Separation", "/SpotRed",
                               "/DeviceCMYK"]},
        raw_content="/CS1 cs 1 scn 72 72 100 100 re f\n")])
    entry = report.color["families"]["separation"]
    assert entry["count"] == 1
    assert report.color["spot_colorants"] == ["SpotRed"]
    assert issue(report, "spot_color_present").severity == "warning"


def test_transparency_and_overprint_extgstate(tmp_path):
    report = coloring(tmp_path, [dict(
        PAGE,
        extgstate={"/GS1": {"/ca": 0.5, "/OP": True}},
        raw_content="/GS1 gs 0 g 72 72 100 100 re f\n")])
    assert report.color["transparency"]["kinds"] == ["alpha"]
    assert issue(report, "transparency_present").severity == "warning"
    assert issue(report, "overprint_present").severity == "info"


def test_small_text_flagged_large_not(tmp_path):
    report = coloring(tmp_path, [
        dict(PAGE, font="embedded", font_size=5, text="tiny"),
        dict(PAGE, font="embedded", font_size=10, text="fine"),
    ])
    small = report.color["small_text"]
    assert small["count"] == 1 and small["pages"] == [1]
    assert small["min_pt"] == 5.0
    assert small["examples"] == [{"page": 1, "size_pt": 5.0}]
    assert small["rule_basis"] == "heuristic"  # coloring-book profile
    assert issue(report, "small_text").severity == "warning"


def test_small_text_effective_size_via_text_matrix(tmp_path):
    # 12 pt font scaled 0.5 by Tm -> 6 pt effective: flagged.
    # 12 pt scaled 2 -> 24 pt: not flagged.
    report = coloring(tmp_path, [dict(
        PAGE, font="embedded", font_size=12, text="scaled",
        raw_content=("BT /F1 12 Tf 0.5 0 0 0.5 72 200 Tm (half) Tj ET\n"
                     "BT /F1 12 Tf 2 0 0 2 72 300 Tm (double) Tj ET\n"))])
    small = report.color["small_text"]
    assert small["count"] == 1
    assert small["min_pt"] == 6.0


def test_thin_line_flagged_thick_not(tmp_path):
    report = coloring(tmp_path, [dict(
        PAGE,
        raw_content=("0.25 w 72 72 m 300 72 l S\n"
                     "1 w 72 200 m 300 200 l S\n"))])
    thin = report.color["thin_lines"]
    assert thin["count"] == 1 and thin["min_pt"] == 0.25
    assert issue(report, "thin_line").severity == "warning"


def test_thin_line_effective_width_via_ctm(tmp_path):
    report = coloring(tmp_path, [dict(
        PAGE,
        raw_content="q 2 0 0 2 0 0 cm 0.25 w 36 36 m 150 36 l S Q\n")])
    # 0.25 pt under a 2x CTM paints 0.5 pt: still below 0.75.
    assert report.color["thin_lines"]["min_pt"] == 0.5
    report2 = coloring(tmp_path, [dict(
        PAGE,
        raw_content="q 4 0 0 4 0 0 cm 0.25 w 36 36 m 100 36 l S Q\n")],
        name="thick.pdf")
    assert report2.color["thin_lines"]["count"] == 0


def test_kdp_cover_rgb_warning_and_verified_basis(tmp_path):
    path = make_pdf(tmp_path / "cover.pdf", [dict(
        width_in=17.5, height_in=11.25,
        raw_content="1 0 0 rg 72 72 100 100 re f\n")])
    profile = load_profile("kdp-cover")
    profile.trim_width_in, profile.trim_height_in = 8.5, 11.0
    profile.page_count = 100
    report = check_pdf(path, profile)
    found = issue(report, "rgb_content_in_print_profile")
    assert found.severity == "warning"
    assert found.details["rule_basis"] == "kdp"
    assert "G201953020" in found.details["source_url"]
    assert found.details["source_checked"] == "2027-01-01"


def test_kdp_interior_rgb_is_info_not_violation(tmp_path):
    pages = [dict(width_in=8.625, height_in=11.25,
                  raw_content="1 0 0 rg 72 72 100 100 re f\n")]
    pages += [dict(width_in=8.625, height_in=11.25)] * 23
    path = make_pdf(tmp_path / "interior.pdf", pages)
    profile = load_profile("kdp-paperback")
    profile.trim_width_in, profile.trim_height_in = 8.5, 11.0
    report = check_pdf(path, profile)
    found = issue(report, "rgb_content_in_print_profile")
    assert found.severity == "info"
    assert "not a KDP violation" in found.message


def test_kdp_small_text_and_thin_line_verified_basis(tmp_path):
    pages = [dict(width_in=8.625, height_in=11.25, font="embedded",
                  font_size=5, text="tiny",
                  raw_content="0.25 w 72 72 m 300 72 l S\n")]
    pages += [dict(width_in=8.625, height_in=11.25)] * 23
    path = make_pdf(tmp_path / "interior.pdf", pages)
    profile = load_profile("kdp-paperback")
    profile.trim_width_in, profile.trim_height_in = 8.5, 11.0
    report = check_pdf(path, profile)
    for code in ("small_text", "thin_line"):
        found = issue(report, code)
        assert found.details["rule_basis"] == "kdp"
        assert found.details["source_checked"] == "2027-01-01"
        assert "verified 2027-01-01" in found.message


def _icc_image_pdf(path: Path) -> Path:
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    profile_stream = DecodedStreamObject()
    profile_stream.set_data(b"synthetic-icc-profile-placeholder")
    profile_stream.update({
        NameObject("/N"): NumberObject(3),
        NameObject("/Alternate"): NameObject("/DeviceRGB"),
    })
    image = DecodedStreamObject()
    image.set_data(bytes([200, 30, 30]) * 100)
    image.update({
        NameObject("/Type"): NameObject("/XObject"),
        NameObject("/Subtype"): NameObject("/Image"),
        NameObject("/Width"): NumberObject(10),
        NameObject("/Height"): NumberObject(10),
        NameObject("/BitsPerComponent"): NumberObject(8),
        NameObject("/ColorSpace"): ArrayObject([
            NameObject("/ICCBased"),
            writer._add_object(profile_stream)]),
    })
    xobjects = DictionaryObject()
    xobjects[NameObject("/Im1")] = writer._add_object(image)
    resources = DictionaryObject()
    resources[NameObject("/XObject")] = xobjects
    page[NameObject("/Resources")] = resources
    content = DecodedStreamObject()
    content.set_data(b"q 72 0 0 72 72 72 cm /Im1 Do Q\n")
    page[NameObject("/Contents")] = writer._add_object(content)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def test_icc_based_image_inventory(tmp_path):
    path = _icc_image_pdf(tmp_path / "icc.pdf")
    profile = load_profile("generic")
    profile.color_check = True
    report = check_pdf(path, profile)
    entry = report.color["families"]["icc_based"]
    assert entry["count"] == 1 and entry["rgb_like"] is True
    assert entry["details"][0]["components"] == 3
    assert entry["details"][0]["alternate"] == "DeviceRGB"
    assert issue(report, "icc_profile_present").severity == "info"
    # Generic profile opted in: RGB is info, not a print warning.
    assert issue(report, "rgb_content_in_print_profile").severity == "info"


def test_output_intent_reported(tmp_path):
    report = coloring(tmp_path, [dict(
        PAGE, output_intent=True,
        raw_content="0 1 1 0 k 72 72 100 100 re f\n")])
    intents = report.color["output_intents"]
    assert len(intents) == 1
    assert intents[0]["subtype"] == "GTS_PDFX"
    assert intents[0]["output_condition_identifier"] == "Synthetic CMYK"
    assert intents[0]["has_dest_output_profile"] is True
    assert "icc_output_intent_missing" not in codes(report)


def test_color_check_off_by_default_generic(tmp_path):
    path = make_pdf(tmp_path / "book.pdf", [dict(
        PAGE, raw_content="1 0 0 rg 72 72 100 100 re f\n")])
    report = check_pdf(path, load_profile("generic"))
    assert report.color == {"enabled": False}
    assert "rgb_content_in_print_profile" not in codes(report)


def test_profile_keys_and_validation():
    profile = profile_from_dict({
        "color_check": True, "min_font_pt": 9, "min_line_pt": None})
    assert profile.color_check is True
    assert profile.min_font_pt == 9.0
    assert profile.min_line_pt is None
    for bad in ({"color_check": "yes"}, {"min_font_pt": -1},
                {"min_line_pt": 0}):
        try:
            profile_from_dict(bad)
        except Exception:
            pass
        else:  # pragma: no cover
            raise AssertionError(bad)


def test_cli_flags_and_json(tmp_path, capsys):
    path = make_pdf(tmp_path / "book.pdf", [dict(
        PAGE, font="embedded", font_size=5, text="tiny",
        raw_content="0.25 w 72 72 m 300 72 l S\n")])
    code = main(["check", "--profile", "coloring-book",
                 "--format", "json", str(path)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    color = payload["files"][0]["color"]
    assert color["enabled"] is True
    assert color["small_text"]["count"] == 1
    assert color["thin_lines"]["count"] == 1
    assert payload["profile"]["color_check"] is True

    # --no-color-check disables; threshold flags re-enable / disable.
    code = main(["check", "--profile", "coloring-book",
                 "--no-color-check", "--format", "json", str(path)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["files"][0]["color"] == {"enabled": False}

    code = main(["check", "--min-font-pt", "0", "--min-line-pt", "0",
                 "--format", "json", str(path)])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    color = payload["files"][0]["color"]
    assert color["enabled"] is True
    assert color["small_text"]["enabled"] is False
    assert color["thin_lines"]["count"] == 0

    assert main(["check", "--min-font-pt", "-2", str(path)]) == 2
    capsys.readouterr()
