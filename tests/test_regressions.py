"""Regression tests from the 2026-12-30 critical review.

Each test pins a defect that was confirmed against the original code:
false passes, silent limit bypasses, data-loss paths, and crashes.
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NullObject,
    NumberObject,
)

from pdf_factory import make_pdf
from printguard import checker
from printguard.checker import check_pdf
from printguard.cli import main
from printguard.profiles import BUILTIN_PROFILES, Profile, ProfileError, profile_from_dict


def codes(report):
    return [issue.code for issue in report.issues]


class RegressionTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, writer, name):
        path = self.dir / name
        with path.open("wb") as handle:
            writer.write(handle)
        return path

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()


class TestProfileValidation(RegressionTestCase):
    def test_nan_and_infinity_rejected(self):
        for data in ({"tolerance_in": float("nan")},
                     {"max_file_size_mb": float("nan")},
                     {"bleed_in": float("inf")},
                     {"trim_width_in": float("nan"), "trim_height_in": 11}):
            with self.assertRaises(ProfileError):
                profile_from_dict(data)

    def test_check_pdf_validates_profile(self):
        path = make_pdf(self.dir / "ok.pdf", [{}])
        with self.assertRaises(ProfileError):
            check_pdf(path, Profile(max_pages=-1))
        with self.assertRaises(ProfileError):
            check_pdf(path, Profile(max_file_size_mb=float("nan")))

    def test_cli_nan_tolerance_and_negative_min_dpi(self):
        path = make_pdf(self.dir / "ok.pdf", [{}])
        code, _, _ = self.run_cli(
            ["check", "--tolerance-in", "nan", "--trim", "1x1", str(path)])
        self.assertEqual(code, 2)
        code, _, _ = self.run_cli(["check", "--min-dpi", "-5", str(path)])
        self.assertEqual(code, 2)


class TestPageGeometry(RegressionTestCase):
    def test_bleedbox_beyond_mediabox_is_not_bleed(self):
        writer = PdfWriter()
        page = writer.add_blank_page(8.5 * 72, 11 * 72)
        page.trimbox.lower_left = (0, 0)
        page.trimbox.upper_right = (8.5 * 72, 11 * 72)
        page.bleedbox.lower_left = (-9, -9)
        page.bleedbox.upper_right = (8.5 * 72 + 9, 11 * 72 + 9)
        report = check_pdf(self.write(writer, "fake.pdf"),
                           BUILTIN_PROFILES["coloring-book"])
        self.assertIn("insufficient_bleed", codes(report))

    def test_cropbox_is_trim_fallback(self):
        writer = PdfWriter()
        page = writer.add_blank_page(9 * 72, 12 * 72)
        page.cropbox.lower_left = (0.25 * 72, 0.5 * 72)
        page.cropbox.upper_right = (8.75 * 72, 11.5 * 72)
        profile = Profile(trim_width_in=8.5, trim_height_in=11.0)
        report = check_pdf(self.write(writer, "crop.pdf"), profile)
        self.assertEqual(report.pages[0]["size_source"], "crop_box_proxy")
        self.assertNotIn("trim_size_mismatch", codes(report))

    def test_user_unit_scales_size(self):
        writer = PdfWriter()
        page = writer.add_blank_page(4.25 * 72, 5.5 * 72)
        page[NameObject("/UserUnit")] = FloatObject(2.0)
        profile = Profile(trim_width_in=8.5, trim_height_in=11.0)
        report = check_pdf(self.write(writer, "uu.pdf"), profile)
        self.assertNotIn("trim_size_mismatch", codes(report))
        self.assertEqual(report.pages[0]["size"]["width_in"], 8.5)

    def test_zero_size_page_is_error(self):
        writer = PdfWriter()
        writer.add_blank_page(0, 0)
        report = check_pdf(self.write(writer, "zero.pdf"),
                           BUILTIN_PROFILES["generic"])
        self.assertIn("invalid_page_size", codes(report))
        self.assertEqual(report.status, "fail")

    def test_inverted_boxes_normalized(self):
        writer = PdfWriter()
        page = writer.add_blank_page(8.75 * 72, 11.25 * 72)
        page.mediabox.lower_left = (8.75 * 72, 11.25 * 72)
        page.mediabox.upper_right = (0, 0)
        page.trimbox.lower_left = (8.625 * 72, 11.125 * 72)
        page.trimbox.upper_right = (0.125 * 72, 0.125 * 72)
        page.bleedbox.lower_left = (8.75 * 72, 11.25 * 72)
        page.bleedbox.upper_right = (0, 0)
        report = check_pdf(self.write(writer, "inv.pdf"),
                           BUILTIN_PROFILES["coloring-book"])
        self.assertNotIn("insufficient_bleed", codes(report))
        self.assertNotIn("trim_size_mismatch", codes(report))


def _font_page(writer, base, embedded):
    page = writer.add_blank_page(612, 792)
    font = DictionaryObject()
    font.update({NameObject("/Type"): NameObject("/Font"),
                 NameObject("/Subtype"): NameObject("/TrueType"),
                 NameObject("/BaseFont"): NameObject("/" + base)})
    descriptor = DictionaryObject()
    descriptor.update({NameObject("/Type"): NameObject("/FontDescriptor"),
                       NameObject("/FontName"): NameObject("/" + base),
                       NameObject("/Flags"): NumberObject(4)})
    if embedded == "file":
        font_file = DecodedStreamObject()
        font_file.set_data(b"x" * 10)
        descriptor[NameObject("/FontFile2")] = writer._add_object(font_file)
    elif embedded == "null":
        descriptor[NameObject("/FontFile2")] = NullObject()
    font[NameObject("/FontDescriptor")] = writer._add_object(descriptor)
    fonts = DictionaryObject()
    fonts[NameObject("/F1")] = writer._add_object(font)
    resources = DictionaryObject()
    resources[NameObject("/Font")] = fonts
    page[NameObject("/Resources")] = resources
    return page


class TestFonts(RegressionTestCase):
    def test_same_name_embedded_and_not_both_reported(self):
        writer = PdfWriter()
        _font_page(writer, "SyntheticSans", "file")
        _font_page(writer, "SyntheticSans", "none")
        report = check_pdf(self.write(writer, "same.pdf"),
                           BUILTIN_PROFILES["generic"])
        self.assertEqual(len(report.fonts), 2)
        self.assertIn("font_not_embedded", codes(report))
        self.assertEqual(report.status, "fail")

    def test_null_font_file_is_not_embedded(self):
        writer = PdfWriter()
        _font_page(writer, "SyntheticSans", "null")
        report = check_pdf(self.write(writer, "null.pdf"),
                           BUILTIN_PROFILES["generic"])
        self.assertFalse(report.fonts[0]["embedded"])
        self.assertIn("font_not_embedded", codes(report))

    def test_mixed_descendants_not_confirmed_embedded(self):
        writer = PdfWriter()
        page = writer.add_blank_page(612, 792)
        descendants = ArrayObject()
        for embedded in ("file", "none"):
            child = DictionaryObject()
            child.update({NameObject("/Type"): NameObject("/Font"),
                          NameObject("/Subtype"): NameObject("/CIDFontType2"),
                          NameObject("/BaseFont"): NameObject("/SyntheticSans")})
            descriptor = DictionaryObject()
            descriptor.update(
                {NameObject("/Type"): NameObject("/FontDescriptor"),
                 NameObject("/FontName"): NameObject("/SyntheticSans"),
                 NameObject("/Flags"): NumberObject(4)})
            if embedded == "file":
                font_file = DecodedStreamObject()
                font_file.set_data(b"x" * 10)
                descriptor[NameObject("/FontFile2")] = writer._add_object(font_file)
            child[NameObject("/FontDescriptor")] = writer._add_object(descriptor)
            descendants.append(writer._add_object(child))
        font = DictionaryObject()
        font.update({NameObject("/Type"): NameObject("/Font"),
                     NameObject("/Subtype"): NameObject("/Type0"),
                     NameObject("/BaseFont"): NameObject("/SyntheticSans"),
                     NameObject("/Encoding"): NameObject("/Identity-H"),
                     NameObject("/DescendantFonts"): descendants})
        fonts = DictionaryObject()
        fonts[NameObject("/F1")] = writer._add_object(font)
        resources = DictionaryObject()
        resources[NameObject("/Font")] = fonts
        page[NameObject("/Resources")] = resources
        report = check_pdf(self.write(writer, "cid.pdf"),
                           BUILTIN_PROFILES["generic"])
        self.assertIsNone(report.fonts[0]["embedded"])
        self.assertIn("font_embedding_unknown", codes(report))

    def test_type3_font_is_embedded(self):
        writer = PdfWriter()
        page = writer.add_blank_page(612, 792)
        font = DictionaryObject()
        font.update({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type3"),
            NameObject("/Name"): NameObject("/MyType3"),
            NameObject("/FontBBox"): ArrayObject([NumberObject(0)] * 4),
            NameObject("/FontMatrix"): ArrayObject(
                [FloatObject(0.001), NumberObject(0), NumberObject(0),
                 FloatObject(0.001), NumberObject(0), NumberObject(0)]),
            NameObject("/CharProcs"): DictionaryObject(),
            NameObject("/Encoding"): DictionaryObject(),
            NameObject("/FirstChar"): NumberObject(32),
            NameObject("/LastChar"): NumberObject(32),
            NameObject("/Widths"): ArrayObject([NumberObject(500)]),
            NameObject("/Resources"): DictionaryObject(),
        })
        fonts = DictionaryObject()
        fonts[NameObject("/F1")] = writer._add_object(font)
        resources = DictionaryObject()
        resources[NameObject("/Font")] = fonts
        page[NameObject("/Resources")] = resources
        report = check_pdf(self.write(writer, "t3.pdf"),
                           BUILTIN_PROFILES["generic"])
        self.assertEqual(report.fonts[0]["name"], "MyType3")
        self.assertTrue(report.fonts[0]["embedded"])
        self.assertNotIn("font_embedding_unknown", codes(report))


class TestImagesAndPassword(RegressionTestCase):
    def test_invalid_image_dimensions_no_fabricated_dpi(self):
        writer = PdfWriter()
        page = writer.add_blank_page(612, 792)
        image = DecodedStreamObject()
        image.set_data(b"\x00" * 30)
        image.update({NameObject("/Type"): NameObject("/XObject"),
                      NameObject("/Subtype"): NameObject("/Image"),
                      NameObject("/Width"): NumberObject(0),
                      NameObject("/Height"): NumberObject(-5),
                      NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
                      NameObject("/BitsPerComponent"): NameObject("/bogus")})
        xobjects = DictionaryObject()
        xobjects[NameObject("/Im1")] = writer._add_object(image)
        resources = DictionaryObject()
        resources[NameObject("/XObject")] = xobjects
        page[NameObject("/Resources")] = resources
        content = DecodedStreamObject()
        content.set_data(b"q 72 0 0 72 0 0 cm /Im1 Do Q")
        page[NameObject("/Contents")] = writer._add_object(content)
        report = check_pdf(self.write(writer, "img.pdf"),
                           BUILTIN_PROFILES["generic"])
        self.assertEqual(len(report.images), 1)
        self.assertIsNone(report.images[0]["effective_dpi"])
        self.assertEqual(report.images[0]["dpi_certainty"],
                         "invalid_dimensions")
        self.assertIsNone(report.images[0]["bits_per_component"])

    def test_icc_colorspace_reports_family_name_only(self):
        writer = PdfWriter()
        page = writer.add_blank_page(612, 792)
        icc = DecodedStreamObject()
        icc.set_data(b"I" * 100)
        icc.update({NameObject("/N"): NumberObject(3)})
        image = DecodedStreamObject()
        image.set_data(b"\x00" * 30)
        image.update({NameObject("/Type"): NameObject("/XObject"),
                      NameObject("/Subtype"): NameObject("/Image"),
                      NameObject("/Width"): NumberObject(10),
                      NameObject("/Height"): NumberObject(10),
                      NameObject("/ColorSpace"): ArrayObject(
                          [NameObject("/ICCBased"), writer._add_object(icc)]),
                      NameObject("/BitsPerComponent"): NumberObject(8)})
        xobjects = DictionaryObject()
        xobjects[NameObject("/Im1")] = writer._add_object(image)
        resources = DictionaryObject()
        resources[NameObject("/XObject")] = xobjects
        page[NameObject("/Resources")] = resources
        report = check_pdf(self.write(writer, "icc.pdf"),
                           BUILTIN_PROFILES["generic"])
        self.assertEqual(report.images[0]["color_space"], "/ICCBased")

    def test_wrong_password_empty_user_password_message(self):
        writer = PdfWriter()
        writer.add_blank_page(612, 792)
        writer.encrypt(user_password="", owner_password="ownerpw")
        report = check_pdf(self.write(writer, "owner.pdf"),
                           BUILTIN_PROFILES["generic"], password="wrongpw")
        issue = next(i for i in report.issues
                     if i.code == "encrypted_pdf_opened")
        self.assertIn("empty password", issue.message)


class TestResourceBudget(RegressionTestCase):
    def test_image_inventory_cap_is_reported(self):
        writer = PdfWriter()
        page = writer.add_blank_page(612, 792)
        image = DecodedStreamObject()
        image.set_data(bytes([1, 2, 3]) * 100)
        image.update({NameObject("/Type"): NameObject("/XObject"),
                      NameObject("/Subtype"): NameObject("/Image"),
                      NameObject("/Width"): NumberObject(10),
                      NameObject("/Height"): NumberObject(10),
                      NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
                      NameObject("/BitsPerComponent"): NumberObject(8)})
        xobjects = DictionaryObject()
        xobjects[NameObject("/Im1")] = writer._add_object(image)
        resources = DictionaryObject()
        resources[NameObject("/XObject")] = xobjects
        page[NameObject("/Resources")] = resources
        content = DecodedStreamObject()
        content.set_data(b"q 72 0 0 72 0 0 cm /Im1 Do Q\n" * 20)
        page[NameObject("/Contents")] = writer._add_object(content)
        path = self.write(writer, "many.pdf")
        original = checker.MAX_IMAGE_ENTRIES
        checker.MAX_IMAGE_ENTRIES = 5
        try:
            report = check_pdf(path, BUILTIN_PROFILES["generic"])
        finally:
            checker.MAX_IMAGE_ENTRIES = original
        self.assertEqual(len(report.images), 5)
        self.assertIn("resource_limit_reached", codes(report))


class TestCliSafety(RegressionTestCase):
    def test_output_must_not_overwrite_input_or_profile(self):
        path = make_pdf(self.dir / "book.pdf", [{}])
        before = path.read_bytes()
        code, _, err = self.run_cli(["check", "-o", str(path), str(path)])
        self.assertEqual(code, 2)
        self.assertEqual(path.read_bytes(), before)
        profile = self.dir / "prof.json"
        profile.write_text('{"name": "x"}', encoding="utf-8")
        code, _, _ = self.run_cli(
            ["check", "--profile", str(profile), "-o", str(profile),
             str(path)])
        self.assertEqual(code, 2)
        self.assertEqual(profile.read_text(encoding="utf-8"), '{"name": "x"}')

    def test_report_requires_explicit_overwrite(self):
        path = make_pdf(self.dir / "book.pdf", [{}])
        before = path.read_bytes()
        target = self.dir / "report.json"
        target.write_text("old", encoding="utf-8")
        code, _, _ = self.run_cli(["check", "-o", str(target), str(path)])
        self.assertEqual(code, 2)
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        code, _, _ = self.run_cli(["check", "--overwrite-report",
                                   "-o", str(target), str(path)])
        self.assertEqual(code, 0)
        self.assertNotEqual(target.read_text(encoding="utf-8"), "old")
        code, _, _ = self.run_cli(["check", "--overwrite-report",
                                   "-o", str(path), str(path)])
        self.assertEqual(code, 2)
        self.assertEqual(path.read_bytes(), before)

    def test_mixed_case_extension_and_dedup(self):
        make_pdf(self.dir / "a.Pdf", [{}])
        make_pdf(self.dir / "b.PDF", [{}])
        path = make_pdf(self.dir / "c.pdf", [{}])
        code, out, _ = self.run_cli(
            ["check", "--format", "json", str(self.dir), str(path)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["file_count"], 3)

    def test_non_utf8_and_ansi_filename(self):
        from printguard.checker import FileReport
        from printguard.report import render_json, render_text, render_html
        profile = BUILTIN_PROFILES["generic"]
        report = FileReport(file="bad\udcff\x1b[31m.pdf")
        for render in (render_json, render_text, render_html):
            output = render([report], profile)
            output.encode("utf-8")
            self.assertNotIn("\x1b", output)
            self.assertNotIn("\udcff", output)
        json.loads(render_json([report], profile))
        # Linux permits arbitrary non-NUL bytes in filenames; Windows
        # and macOS do not. Retain the original end-to-end test on Linux.
        if sys.platform.startswith("linux"):
            path = self.dir / os.fsdecode(b"bad\xff\x1b[31m.pdf")
            make_pdf(path, [{}])
            target = self.dir / "report.json"
            code, _, _ = self.run_cli(
                ["check", "--format", "json", "-o", str(target), str(path)])
            self.assertEqual(code, 0)
            json.loads(target.read_text(encoding="utf-8"))
            code, out, _ = self.run_cli(["check", str(path)])
            self.assertEqual(code, 0)
            self.assertNotIn("\x1b", out)


if __name__ == "__main__":
    unittest.main()
