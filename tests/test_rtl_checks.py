"""Arabic / RTL checks (v0.7.0).

KDP basis verified 2027-01-01: Arabic is eBook only (paperback
publishing for Arabic isn't currently available); RTL paperback
printing is supported only in Hebrew, Yiddish and Japanese; RTL
pagination puts odd numbers on left pages (gutter right) and even
numbers on right pages (gutter left). All PDFs are generated
programmatically; Arabic text uses a ToUnicode CMap in the factory
so extraction returns exact code points.
"""

from __future__ import annotations

import json

from printguard import rtl_checks
from printguard.checker import check_pdf
from printguard.cli import main
from printguard.profiles import ProfileError, load_profile, profile_from_dict
from printguard.report import render_json, render_text

from pdf_factory import make_pdf

ARABIC = "\u0633\u0644\u0627\u0645 \u0628\u0627\u0644\u0639\u0627\u0644\u0645"          # normal Arabic code points
PRESENTATION = "\ufeb3\ufefc\ufee1"   # presentation forms U+FEB3 U+FEFC U+FEE1
HEBREW = "\u05e9\u05dc\u05d5\u05dd"


def codes(report):
    return [issue.code for issue in report.issues]


def issue(report, code):
    return next(i for i in report.issues if i.code == code)


def check(tmp_path, pages, profile="generic", name="book.pdf", **overrides):
    path = make_pdf(tmp_path / name, pages)
    prof = load_profile(profile)
    for key, value in overrides.items():
        setattr(prof, key, value)
    return check_pdf(path, prof), prof


# --- unit: script counting -------------------------------------------

def test_count_normal_arabic_not_presentation():
    counts = rtl_checks.count_script_chars(ARABIC)
    assert counts["arabic_chars"] == 11
    assert counts["presentation_form_chars"] == 0


def test_count_presentation_forms_both_blocks():
    # U+FEB3 (Forms-B), U+FB50 (Forms-A), U+FEFF excluded (BOM).
    counts = rtl_checks.count_script_chars("\ufeb3\ufb50\ufeff")
    assert counts["presentation_form_chars"] == 2
    assert counts["arabic_chars"] == 0


def test_count_arabic_supplement_and_extended_and_hebrew():
    counts = rtl_checks.count_script_chars("\u0750\u08a0" + HEBREW)
    assert counts["arabic_chars"] == 2
    assert counts["hebrew_chars"] == 4


# --- Arabic detection -------------------------------------------------

def test_normal_arabic_embedded_font_no_warnings(tmp_path):
    report, _ = check(tmp_path, [
        {"unicode_text": ARABIC, "unicode_font": "embedded"}])
    assert report.rtl["enabled"] is True
    assert report.rtl["arabic_chars"] == 11
    assert report.rtl["presentation_form_chars"] == 0
    assert report.rtl["arabic_pages"] == [1]
    assert report.rtl["first_page_arabic"] is True
    assert report.rtl["last_page_arabic"] is True
    assert "arabic_presentation_forms" not in codes(report)
    assert "arabic_font_not_embedded" not in codes(report)
    # Generic LTR profile: informational nudge towards --rtl.
    found = issue(report, "arabic_text_detected")
    assert found.severity == "info"


def test_presentation_forms_flagged(tmp_path):
    report, _ = check(tmp_path, [
        {"unicode_text": PRESENTATION, "unicode_font": "embedded"}],
        rtl=True)
    assert report.rtl["presentation_form_chars"] == 3
    assert report.rtl["presentation_form_pages"] == [1]
    found = issue(report, "arabic_presentation_forms")
    assert found.severity == "warning"
    assert found.details["count"] == 3
    assert found.details["pages"] == [1]
    assert "search" in found.message


def test_arabic_font_not_embedded(tmp_path):
    report, _ = check(tmp_path, [
        {"unicode_text": ARABIC, "unicode_font": "not-embedded"}],
        rtl=True)
    found = issue(report, "arabic_font_not_embedded")
    assert found.severity == "warning"
    assert found.details["pages"] == [1]
    assert found.details["fonts"][0]["embedded"] is False
    assert report.rtl["fonts_on_arabic_pages"][0]["pages"] == [1]


def test_arabic_standard14_font_not_embedded(tmp_path):
    report, _ = check(tmp_path, [
        {"unicode_text": ARABIC, "unicode_font": "standard"}],
        rtl=True)
    found = issue(report, "arabic_font_not_embedded")
    assert found.details["fonts"][0]["standard_14"] is True


def test_no_arabic_no_rtl_issues(tmp_path):
    report, _ = check(tmp_path, [{"font": "embedded"}])
    assert report.rtl["arabic_chars"] == 0
    assert not [c for c in codes(report) if c.startswith("arabic_")]
    assert "rtl_metadata_missing" not in codes(report)


# --- KDP Arabic basis --------------------------------------------------

def test_arabic_in_kdp_paperback_warns_unsupported(tmp_path):
    report, _ = check(tmp_path, [
        {"width_in": 6.125, "height_in": 9.25, "bleed_box": True,
         "unicode_text": ARABIC, "unicode_font": "embedded"}],
        profile="kdp-paperback", trim_width_in=6.0, trim_height_in=9.0)
    found = issue(report, "arabic_kdp_paperback_unsupported")
    assert found.severity == "warning"
    assert found.details["rule_basis"] == "kdp"
    assert found.details["source_checked"] == "2027-01-01"
    assert "GUQT4C8J6RR6V8TY" in found.details["source_url"]
    assert "eBook only" in found.message
    assert report.rtl["kdp_arabic_basis"][
        "arabic_paperback_supported"] is False


def test_kdp_paperback_rtl_profile_is_not_arabic_route(tmp_path):
    prof = load_profile("kdp-paperback-rtl")
    assert prof.rtl is True
    assert prof.provider == "kdp-interior"
    assert prof.content_geometry is True
    assert "Hebrew, Yiddish and Japanese" in prof.description
    assert "Arabic paperback publishing isn't" in prof.description
    # Arabic text under the RTL KDP profile still warns: KDP has no
    # Arabic paperback, RTL profile or not.
    report, _ = check(tmp_path, [
        {"width_in": 6.125, "height_in": 9.25, "bleed_box": True,
         "unicode_text": ARABIC, "unicode_font": "embedded"}],
        profile="kdp-paperback-rtl",
        trim_width_in=6.0, trim_height_in=9.0)
    assert "arabic_kdp_paperback_unsupported" in codes(report)


def test_hebrew_rtl_kdp_no_arabic_warning(tmp_path):
    report, _ = check(tmp_path, [
        {"width_in": 6.125, "height_in": 9.25, "bleed_box": True,
         "unicode_text": HEBREW, "unicode_font": "embedded"}],
        profile="kdp-paperback-rtl",
        trim_width_in=6.0, trim_height_in=9.0)
    assert report.rtl["hebrew_chars"] == 4
    assert report.rtl["arabic_chars"] == 0
    assert "arabic_kdp_paperback_unsupported" not in codes(report)
    assert "arabic_font_not_embedded" not in codes(report)


# --- RTL gutter / bleed geometry --------------------------------------

def _geometry_report(tmp_path, rtl):
    # Rect 0.2 in from the right edge on page 1, 0.2 in from the
    # left edge on page 2 (inside both safe 0.25 and gutter 0.375).
    pages = [
        {"rect_in": (8.2, 5.0, 0.1, 1.0)},
        {"rect_in": (0.2, 5.0, 0.1, 1.0)},
    ]
    return check(tmp_path, pages, rtl=rtl, content_geometry=True)[0]


def test_rtl_gutter_side_reversed_in_geometry(tmp_path):
    report = _geometry_report(tmp_path, rtl=True)
    page1 = report.pages[0]["content_geometry"]
    page2 = report.pages[1]["content_geometry"]
    assert page1["rtl"] is True
    assert page1["reading_direction"] == "rtl"
    assert page1["gutter_side"] == "right"   # odd: left-hand page
    assert page1["outside_side"] == "left"
    assert page2["gutter_side"] == "left"    # even: right-hand page
    assert page2["outside_side"] == "right"
    gutter = [i for i in report.issues
              if i.code == "content_in_gutter_margin"]
    assert [i.page for i in gutter] == [1, 2]
    assert "gutter (right)" in gutter[0].message
    assert "gutter (left)" in gutter[1].message
    assert gutter[0].details["gutter_side"] == "right"


def test_ltr_gutter_side_unchanged(tmp_path):
    report = _geometry_report(tmp_path, rtl=False)
    assert report.pages[0]["content_geometry"]["gutter_side"] == "left"
    assert report.pages[1]["content_geometry"]["gutter_side"] == "right"
    # Same rects are near the outside (safe-margin) edge in LTR.
    assert "content_in_gutter_margin" not in codes(report)
    assert "content_too_close_to_trim" in codes(report)


def test_rtl_insufficient_bleed_inside_edge_reversed(tmp_path):
    # Page exactly trim size with BleedBox = page: bleed margins are
    # 0 everywhere; required sides exclude the gutter edge only.
    pages = [{"width_in": 6.0, "height_in": 9.0, "bleed_box": True},
             {"width_in": 6.0, "height_in": 9.0, "bleed_box": True}]
    report, _ = check(tmp_path, pages, profile="kdp-paperback-rtl",
                      trim_width_in=6.0, trim_height_in=9.0)
    short = [i for i in report.issues if i.code == "insufficient_bleed"]
    assert len(short) == 2
    # RTL page 1: gutter right, so left/top/bottom are required.
    assert "left (0 in)" in short[0].message
    assert "right (0 in)" not in short[0].message
    # RTL page 2: gutter left, so right/top/bottom are required.
    assert "right (0 in)" in short[1].message
    assert "left (0 in)" not in short[1].message


def test_rtl_single_sided_pattern_unaffected(tmp_path):
    art = {"rect_in": (1.0, 1.0, 2.0, 2.0)}
    report, _ = check(tmp_path, [art, {}, art, {}],
                      rtl=True, single_sided=True,
                      blank_page_check=True)
    assert "single_sided_pattern_break" not in codes(report)
    assert "single_sided_pattern_ok" in codes(report)


# --- metadata ----------------------------------------------------------

def test_rtl_metadata_present_no_finding(tmp_path):
    report, _ = check(tmp_path, [
        {"unicode_text": ARABIC, "unicode_font": "embedded",
         "catalog_lang": "ar-EG", "viewer_direction": "R2L"}],
        rtl=True)
    assert report.rtl["metadata"] == {
        "catalog_lang": "ar-EG", "lang_is_arabic": True,
        "viewer_direction": "R2L", "direction_is_r2l": True}
    assert "rtl_metadata_missing" not in codes(report)


def test_rtl_metadata_missing_is_info_heuristic(tmp_path):
    report, _ = check(tmp_path, [
        {"unicode_text": ARABIC, "unicode_font": "embedded"}],
        rtl=True)
    found = issue(report, "rtl_metadata_missing")
    assert found.severity == "info"
    assert found.details["rule_basis"] == "heuristic"
    assert set(found.details["missing"]) == {
        "ViewerPreferences Direction R2L", "catalog /Lang ar*"}


def test_rtl_metadata_partial_and_wrong_lang(tmp_path):
    report, _ = check(tmp_path, [
        {"unicode_text": ARABIC, "unicode_font": "embedded",
         "catalog_lang": "en", "viewer_direction": "R2L"}],
        rtl=True)
    found = issue(report, "rtl_metadata_missing")
    assert found.details["missing"] == ["catalog /Lang ar*"]
    assert report.rtl["metadata"]["lang_is_arabic"] is False


def test_metadata_not_expected_without_rtl(tmp_path):
    report, _ = check(tmp_path, [
        {"unicode_text": ARABIC, "unicode_font": "embedded"}])
    assert "rtl_metadata_missing" not in codes(report)


# --- page order info / extraction failure ------------------------------

def test_rtl_page_order_info_first_last(tmp_path):
    report, _ = check(tmp_path, [
        {"unicode_text": ARABIC, "unicode_font": "embedded"},
        {},
        {"font": "embedded"}],
        rtl=True)
    assert report.rtl["first_page_arabic"] is True
    assert report.rtl["last_page_arabic"] is False
    found = issue(report, "rtl_page_order_info")
    assert found.severity == "info"
    assert "cannot prove" in found.message
    assert found.details["first_page_arabic"] is True
    assert found.details["last_page_arabic"] is False


class _FailingPage:
    def extract_text(self):
        raise RuntimeError("boom")


class _FakeReader:
    trailer = {"/Root": {}}


def test_extraction_failure_partial_only_warns_when_rtl():
    summary, issues = rtl_checks.analyze(
        _FakeReader(), [_FailingPage()], [], rtl=True, provider=None)
    assert summary["partial"] is True
    assert summary["extraction_failed_pages"] == [1]
    assert [i[0] for i in issues] == [
        "rtl_metadata_missing", "rtl_page_order_info",
        "rtl_text_extraction_partial"]
    summary, issues = rtl_checks.analyze(
        _FakeReader(), [_FailingPage()], [], rtl=False, provider=None)
    assert summary["partial"] is True
    assert issues == []


# --- CLI / profile / reports -------------------------------------------

def test_cli_rtl_and_no_rtl(tmp_path, capsys):
    path = make_pdf(tmp_path / "ar.pdf", [
        {"unicode_text": ARABIC, "unicode_font": "embedded"}])
    assert main(["check", "--rtl", "--format", "json",
                 str(path)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["profile"]["rtl"] is True
    assert payload["files"][0]["rtl"]["rtl"] is True
    assert payload["files"][0]["rtl"]["arabic_chars"] == 11
    assert main(["check", "--profile", "kdp-paperback-rtl",
                 "--no-rtl", "--trim", "6x9", "--format", "json",
                 str(path)]) in (0, 1)
    payload = json.loads(capsys.readouterr().out)
    assert payload["profile"]["rtl"] is False
    assert payload["files"][0]["rtl"]["reading_direction"] == "ltr"


def test_cli_profiles_lists_rtl(capsys):
    assert main(["profiles"]) == 0
    out = capsys.readouterr().out
    assert "kdp-paperback-rtl" in out
    assert "Arabic paperback" in out


def test_custom_profile_rtl_key():
    prof = profile_from_dict({"name": "arabic-print", "rtl": True})
    assert prof.rtl is True
    try:
        profile_from_dict({"rtl": "yes"})
    except ProfileError:
        pass
    else:  # pragma: no cover
        raise AssertionError("rtl must be a boolean")


def test_text_and_json_report_rtl_section(tmp_path):
    report, prof = check(tmp_path, [
        {"unicode_text": ARABIC, "unicode_font": "embedded"}],
        rtl=True)
    text = render_text([report], prof)
    assert "rtl: RTL pagination | Arabic chars: 11" in text
    payload = json.loads(render_json([report], prof))
    assert payload["files"][0]["rtl"]["arabic_pages"] == [1]
    assert any("Arabic is eBook only" in note
               for note in payload["notes"])
