"""Safe fix (v0.9.0): TrimBox/BleedBox/CropBox + metadata on a NEW copy.

The input must never be modified, an existing output needs --force,
and --force never allows overwriting the input.
"""

import hashlib
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, DecodedStreamObject, FloatObject,
                           NameObject)

from pdf_factory import make_pdf
from printguard import __version__
from printguard.checker import check_pdf
from printguard.cli import main
from printguard.fix import (BOX_ISSUE_CODES, FixError, FixOptions,
                            fix_mode, fix_pdf, plan_page_boxes)
from printguard.profiles import load_profile

KDP_PAGE = {"width_in": 8.625, "height_in": 11.25}  # 8.5x11 + 3-edge bleed


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def raw_box(page, name):
    raw = page.get(name)
    if raw is None:
        return None
    return [float(v) for v in raw.get_object()]


def boxes(path):
    reader = PdfReader(str(path))
    return [(raw_box(p, "/TrimBox"), raw_box(p, "/BleedBox"),
             raw_box(p, "/CropBox")) for p in reader.pages]


def add_metadata_and_xmp(path, metadata):
    reader = PdfReader(str(path))
    writer = PdfWriter(clone_from=reader)
    writer.add_metadata(metadata)
    xmp = DecodedStreamObject()
    xmp.set_data(b"<x:xmpmeta xmlns:x='adobe:ns:meta/'></x:xmpmeta>")
    xmp.update({NameObject("/Type"): NameObject("/Metadata"),
                NameObject("/Subtype"): NameObject("/XML")})
    writer._root_object[NameObject("/Metadata")] = \
        writer._add_object(xmp)
    tmp = Path(str(path) + ".tmp")
    with tmp.open("wb") as handle:
        writer.write(handle)
    tmp.replace(path)


def kdp_profile(rtl=False):
    profile = load_profile("kdp-paperback-rtl" if rtl else "kdp-paperback")
    profile.trim_width_in, profile.trim_height_in = 8.5, 11.0
    return profile


class FixTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env or {}):
            with redirect_stdout(out), redirect_stderr(err):
                code = main(argv)
        return code, out.getvalue(), err.getvalue()


class TestVersionAndModes(FixTestCase):
    def test_version(self):
        # The packaging tests separately verify the metadata version.
        # Check the CLI exposes the same version, without pinning a stale
        # historical version in this regression suite.
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertEqual(out.getvalue().strip(),
                         f"printguard {__version__}")

    def test_modes(self):
        self.assertEqual(fix_mode(load_profile("kdp-paperback")),
                         "interior-gutter-flush")
        self.assertEqual(fix_mode(load_profile("kdp-hardcover")),
                         "interior-gutter-flush")
        self.assertEqual(fix_mode(load_profile("ingramspark")),
                         "interior-gutter-flush")
        self.assertEqual(fix_mode(load_profile("kdp-cover")),
                         "cover-all-sides")
        self.assertEqual(fix_mode(load_profile("ingramspark-cover")),
                         "cover-all-sides")
        self.assertEqual(fix_mode(load_profile("cover")),
                         "cover-all-sides")
        self.assertEqual(fix_mode(load_profile("coloring-book")),
                         "generic-centered")
        self.assertEqual(fix_mode(load_profile("generic")),
                         "generic-centered")


class TestKdpInteriorGeometry(FixTestCase):
    def test_gutter_flush_exact_boxes_and_input_unchanged(self):
        src = make_pdf(self.dir / "book.pdf",
                       [dict(KDP_PAGE, font="embedded",
                             image_px=(20, 20))] * 2)
        before_hash = sha256(src)
        content_before = [p.get_contents().get_data()
                          for p in PdfReader(str(src)).pages]
        out = self.dir / "book-fixed.pdf"
        report = fix_pdf(src, out, kdp_profile(),
                         options=FixOptions(title="My Book",
                                            author="An Author"))
        self.assertTrue(out.is_file())
        self.assertEqual(sha256(src), before_hash)
        self.assertTrue(report["input_unchanged"])
        self.assertTrue(report["output"]["written"])
        # Page 1 (right-hand, gutter left): trim flush left.
        # Page 2 (left-hand, gutter right): trim flush right.
        self.assertEqual(boxes(out), [
            ([0.0, 9.0, 612.0, 801.0], [0.0, 0.0, 621.0, 810.0],
             [0.0, 0.0, 621.0, 810.0]),
            ([9.0, 9.0, 621.0, 801.0], [0.0, 0.0, 621.0, 810.0],
             [0.0, 0.0, 621.0, 810.0]),
        ])
        # Content streams copied without intentional change.
        content_after = [p.get_contents().get_data()
                         for p in PdfReader(str(out)).pages]
        self.assertEqual(content_before, content_after)
        # Recheck: box issues gone (page-count error remains, honestly).
        self.assertEqual(report["recheck"]["box_issues_before"], 4)
        self.assertEqual(report["recheck"]["box_issues_after"], 0)
        self.assertTrue(report["recheck"]["box_issues_improved"])
        check = check_pdf(out, kdp_profile())
        self.assertFalse([i for i in check.issues
                          if i.code in BOX_ISSUE_CODES])
        self.assertIn("too_few_pages", [i.code for i in check.issues])

    def test_rtl_reverses_gutter(self):
        src = make_pdf(self.dir / "rtl.pdf", [dict(KDP_PAGE)] * 2)
        out = self.dir / "rtl-fixed.pdf"
        fix_pdf(src, out, kdp_profile(rtl=True))
        # RTL: page 1 left-hand (gutter right), page 2 right-hand.
        self.assertEqual(boxes(out)[0][0], [9.0, 9.0, 621.0, 801.0])
        self.assertEqual(boxes(out)[1][0], [0.0, 9.0, 612.0, 801.0])

    def test_trim_size_page_bleed_clipped_with_warning(self):
        src = make_pdf(self.dir / "nobleed.pdf",
                       [{"width_in": 8.5, "height_in": 11}] * 2)
        out = self.dir / "nobleed-fixed.pdf"
        report = fix_pdf(src, out, kdp_profile())
        self.assertEqual(boxes(out)[0][0], [0.0, 0.0, 612.0, 792.0])
        self.assertEqual(boxes(out)[0][1], [0.0, 0.0, 612.0, 792.0])
        self.assertTrue(any("clipped" in w
                            for w in report["warnings"]))
        # Missing boxes fixed; insufficient bleed remains truthful.
        after = report["recheck"]["after"]["box_issue_counts"]
        self.assertEqual(after["missing_trimbox"], 0)
        self.assertEqual(after["missing_bleedbox"], 0)
        self.assertEqual(after["insufficient_bleed"], 2)

    def test_oversize_page_block_centred(self):
        # Crop-marks style export: trim + 0.5 in both dimensions.
        src = make_pdf(self.dir / "marks.pdf",
                       [{"width_in": 9.0, "height_in": 11.5}])
        out = self.dir / "marks-fixed.pdf"
        report = fix_pdf(src, out, kdp_profile())
        # Block 8.625 x 11.25 centred in 9 x 11.5 page:
        # gutter offset (648-621)/2=13.5, vertical (828-810)/2=9.
        self.assertEqual(boxes(out)[0][0], [13.5, 18.0, 625.5, 810.0])
        self.assertEqual(boxes(out)[0][1], [13.5, 9.0, 634.5, 819.0])
        self.assertTrue(any("larger than trim+bleed" in w
                            for w in report["warnings"]))

    def test_page_smaller_than_trim_refused_no_output(self):
        src = make_pdf(self.dir / "small.pdf",
                       [{"width_in": 6, "height_in": 9}])
        out = self.dir / "small-fixed.pdf"
        with self.assertRaises(FixError):
            fix_pdf(src, out, kdp_profile())
        self.assertFalse(out.exists())

    def test_existing_wrong_boxes_overwritten_and_reported(self):
        src = make_pdf(self.dir / "wrong.pdf",
                       [dict(KDP_PAGE, trim_inset_in=0.5,
                             bleed_box=True)])
        out = self.dir / "wrong-fixed.pdf"
        report = fix_pdf(src, out, kdp_profile())
        self.assertEqual(boxes(out)[0][0], [0.0, 9.0, 612.0, 801.0])
        self.assertTrue(any("TrimBox [36 36 585 774]" in c
                            for c in report["pages"][0]["changes"]))


class TestGenericAndCoverGeometry(FixTestCase):
    def test_generic_centered(self):
        src = make_pdf(self.dir / "coloring.pdf",
                       [{"width_in": 8.75, "height_in": 11.25}])
        out = self.dir / "coloring-fixed.pdf"
        fix_pdf(src, out, load_profile("coloring-book"))
        self.assertEqual(boxes(out), [
            ([9.0, 9.0, 621.0, 801.0], [0.0, 0.0, 630.0, 810.0],
             [0.0, 0.0, 630.0, 810.0])])

    def test_cover_all_sides(self):
        profile = load_profile("cover")
        profile.trim_width_in, profile.trim_height_in = 17.0, 11.0
        src = make_pdf(self.dir / "cover.pdf",
                       [{"width_in": 17.25, "height_in": 11.25}])
        out = self.dir / "cover-fixed.pdf"
        report = fix_pdf(src, out, profile)
        self.assertEqual(boxes(out)[0][0], [9.0, 9.0, 1233.0, 801.0])
        self.assertEqual(boxes(out)[0][1], [0.0, 0.0, 1242.0, 810.0])
        self.assertTrue(any("full cover/spread" in w
                            for w in report["warnings"]))

    def test_kdp_cover_computed_from_page_count(self):
        # Book trim 8.5x11, 100 pages white: spine 0.2252 in,
        # full cover incl. bleed 17.4752 x 11.25 in.
        profile = load_profile("kdp-cover")
        profile.trim_width_in, profile.trim_height_in = 8.5, 11.0
        profile.page_count = 100
        src = make_pdf(self.dir / "kdpcover.pdf",
                       [{"width_in": 17.4752, "height_in": 11.25}])
        out = self.dir / "kdpcover-fixed.pdf"
        report = fix_pdf(src, out, profile)
        self.assertEqual(report["trim_in"]["source"],
                         "kdp_cover_computed_from_book_trim_page_count_paper")
        trim, bleed, _crop = boxes(out)[0]
        self.assertAlmostEqual(trim[0], 9.0, places=2)
        self.assertAlmostEqual(trim[2] - trim[0],
                               (17.4752 - 0.25) * 72, places=1)
        self.assertAlmostEqual(bleed[2], 17.4752 * 72, places=1)

    def test_plan_rotated_and_user_unit(self):
        plan = plan_page_boxes(
            media=(0, 0, 810, 621), crop=None, trim_width_in=8.5,
            trim_height_in=11.0, bleed_in=0.125,
            mode="interior-gutter-flush", page_no=1, rotation=90)
        self.assertEqual(plan["gutter_edge"], "bottom")
        self.assertEqual(plan["trim_box"], (9.0, 0.0, 801.0, 612.0))
        self.assertEqual(plan["bleed_box"], (0.0, 0.0, 810.0, 621.0))
        plan = plan_page_boxes(
            media=(0, 0, 310.5, 405), crop=None, trim_width_in=8.5,
            trim_height_in=11.0, bleed_in=0.125,
            mode="interior-gutter-flush", page_no=1, user_unit=2.0)
        self.assertEqual(plan["trim_box"], (0.0, 4.5, 306.0, 400.5))
        self.assertEqual(plan["bleed_box"], (0.0, 0.0, 310.5, 405.0))


class TestSafetyRefusals(FixTestCase):
    def setUp(self):
        super().setUp()
        self.src = make_pdf(self.dir / "book.pdf", [dict(KDP_PAGE)] * 2)
        self.src_hash = sha256(self.src)

    def test_refuse_same_path_even_with_force(self):
        for options in (FixOptions(), FixOptions(force=True),
                        FixOptions(dry_run=True)):
            with self.assertRaises(FixError):
                fix_pdf(self.src, self.src, kdp_profile(),
                        options=options)
        self.assertEqual(sha256(self.src), self.src_hash)

    def test_refuse_symlink_and_hardlink_alias(self):
        link = self.dir / "alias.pdf"
        try:
            link.symlink_to(self.src)
        except OSError:
            self.skipTest("symlinks unavailable")
        with self.assertRaises(FixError):
            fix_pdf(self.src, link, kdp_profile(),
                    options=FixOptions(force=True))
        hard = self.dir / "hard.pdf"
        try:
            os.link(self.src, hard)
        except OSError:
            self.skipTest("hard links unavailable")
        with self.assertRaises(FixError):
            fix_pdf(self.src, hard, kdp_profile(),
                    options=FixOptions(force=True))
        self.assertEqual(sha256(self.src), self.src_hash)

    def test_refuse_existing_without_force_then_force_overwrites(self):
        out = self.dir / "out.pdf"
        out.write_bytes(b"previous content")
        with self.assertRaises(FixError):
            fix_pdf(self.src, out, kdp_profile())
        self.assertEqual(out.read_bytes(), b"previous content")
        fix_pdf(self.src, out, kdp_profile(),
                options=FixOptions(force=True))
        self.assertEqual(boxes(out)[0][0], [0.0, 9.0, 612.0, 801.0])
        self.assertEqual(sha256(self.src), self.src_hash)

    def test_fix_does_not_clobber_concurrent_destination(self):
        from printguard import output_safety
        original = output_safety.publish_temp
        out = self.dir / "concurrent.pdf"

        def competing_writer(temp, destination, *, replace=False):
            out.write_bytes(b"concurrent writer")
            return original(temp, destination, replace=replace)

        with mock.patch("printguard.output_safety.publish_temp",
                        side_effect=competing_writer):
            with self.assertRaises(FixError):
                fix_pdf(self.src, out, kdp_profile())
        self.assertEqual(out.read_bytes(), b"concurrent writer")
        self.assertEqual(sha256(self.src), self.src_hash)
        self.assertFalse(list(self.dir.glob(".printguard-fix-*")))

    def test_missing_output_and_missing_dir_refused(self):
        with self.assertRaises(FixError):
            fix_pdf(self.src, None, kdp_profile())
        with self.assertRaises(FixError):
            fix_pdf(self.src, self.dir / "nope" / "out.pdf",
                    kdp_profile())
        with self.assertRaises(FixError):
            fix_pdf(self.dir / "missing.pdf", self.dir / "o.pdf",
                    kdp_profile())

    def test_no_trim_refused_but_no_boxes_metadata_only(self):
        out = self.dir / "meta.pdf"
        with self.assertRaises(FixError):
            fix_pdf(self.src, out, load_profile("generic"))
        self.assertFalse(out.exists())
        report = fix_pdf(self.src, out, load_profile("generic"),
                         options=FixOptions(no_boxes=True,
                                            title="Only Meta"))
        self.assertIsNone(report["mode"])
        self.assertEqual(boxes(out), [(None, None, None)] * 2)
        meta = dict(PdfReader(str(out)).metadata or {})
        self.assertEqual(meta["/Title"], "Only Meta")


class TestMetadata(FixTestCase):
    def setUp(self):
        super().setUp()
        self.src = make_pdf(self.dir / "book.pdf", [dict(KDP_PAGE)] * 2)
        add_metadata_and_xmp(self.src, {
            "/Title": "Old Title", "/Author": "Old Author",
            "/Creator": "OldCreator", "/Producer": "OldProducer",
            "/Subject": "Keep Me"})

    def test_set_title_author_producer_preserve_rest(self):
        out = self.dir / "out.pdf"
        report = fix_pdf(self.src, out, kdp_profile(),
                         options=FixOptions(title="New Title",
                                            author="New Author",
                                            producer="My Producer"))
        meta = dict(PdfReader(str(out)).metadata or {})
        self.assertEqual(meta["/Title"], "New Title")
        self.assertEqual(meta["/Author"], "New Author")
        self.assertEqual(meta["/Producer"], "My Producer")
        self.assertEqual(meta["/Subject"], "Keep Me")
        self.assertEqual(meta["/Creator"],
                         f"CreaCrafKit PrintGuard {__version__}")
        # XMP preserved, with a warning that it may be stale.
        self.assertTrue(report["metadata"]["xmp_present_after"])
        self.assertTrue(any("XMP" in w for w in report["warnings"]))
        self.assertTrue(any("KDP asks for no metadata" in w
                            for w in report["warnings"]))

    def test_empty_value_removes_entry(self):
        out = self.dir / "out.pdf"
        fix_pdf(self.src, out, kdp_profile(),
                options=FixOptions(title="", creator=""))
        meta = dict(PdfReader(str(out)).metadata or {})
        self.assertNotIn("/Title", meta)
        self.assertNotIn("/Creator", meta)
        self.assertEqual(meta["/Author"], "Old Author")
        self.assertEqual(meta["/Producer"], "OldProducer")

    def test_strip_metadata_removes_info_and_xmp(self):
        out = self.dir / "out.pdf"
        report = fix_pdf(self.src, out, kdp_profile(),
                         options=FixOptions(strip_metadata=True))
        reader = PdfReader(str(out))
        self.assertEqual(dict(reader.metadata or {}), {})
        self.assertIsNone(reader.trailer["/Root"].get("/Metadata"))
        self.assertEqual(report["metadata"]["after"], {})
        self.assertFalse(report["metadata"]["xmp_present_after"])

    def test_strip_conflicts_with_setters(self):
        out = self.dir / "out.pdf"
        with self.assertRaises(FixError):
            fix_pdf(self.src, out, kdp_profile(),
                    options=FixOptions(strip_metadata=True,
                                       title="Nope"))
        self.assertFalse(out.exists())


class TestCropBoxDecision(FixTestCase):
    def _src_with_crop(self):
        src = make_pdf(self.dir / "crop.pdf", [dict(KDP_PAGE)])
        reader = PdfReader(str(src))
        writer = PdfWriter(clone_from=reader)
        # Stale CropBox at trim size, hiding the bleed area.
        writer.pages[0][NameObject("/CropBox")] = ArrayObject(
            [FloatObject(v) for v in (0, 9, 612, 801)])
        tmp = self.dir / "crop2.pdf"
        with tmp.open("wb") as handle:
            writer.write(handle)
        return tmp

    def test_cropbox_set_to_bleedbox_by_default(self):
        src = self._src_with_crop()
        out = self.dir / "out.pdf"
        fix_pdf(src, out, kdp_profile())
        self.assertEqual(boxes(out)[0][2], [0.0, 0.0, 621.0, 810.0])

    def test_keep_cropbox_leaves_it_and_warns(self):
        src = self._src_with_crop()
        out = self.dir / "out.pdf"
        report = fix_pdf(src, out, kdp_profile(),
                         options=FixOptions(keep_cropbox=True))
        self.assertEqual(boxes(out)[0][2], [0.0, 9.0, 612.0, 801.0])
        self.assertTrue(any("kept CropBox is smaller" in w
                            for w in report["warnings"]))


class TestDryRunAndCli(FixTestCase):
    def setUp(self):
        super().setUp()
        self.src = make_pdf(self.dir / "book.pdf", [dict(KDP_PAGE)] * 2)

    def test_dry_run_no_file_planned_changes(self):
        out = self.dir / "planned.pdf"
        report = fix_pdf(self.src, out, kdp_profile(),
                         options=FixOptions(dry_run=True,
                                            strip_metadata=True))
        self.assertFalse(out.exists())
        self.assertTrue(report["dry_run"])
        self.assertFalse(report["output"]["written"])
        self.assertIsNone(report["recheck"]["after"])
        self.assertEqual(report["pages"][0]["new"]["trim_box_pt"],
                         [0.0, 9.0, 612.0, 801.0])
        self.assertTrue(report["input_unchanged"])

    def test_cli_fix_json_and_exit_codes(self):
        out = self.dir / "fixed.pdf"
        code, stdout, _ = self.run_cli([
            "fix", str(self.src), "-o", str(out),
            "--profile", "kdp-paperback", "--trim", "8.5x11",
            "--strip-metadata", "--format", "json"])
        # Written, but re-check still errors (2 pages < KDP minimum).
        self.assertEqual(code, 1)
        payload = json.loads(stdout)
        self.assertEqual(payload["command"], "fix")
        self.assertEqual(payload["version"], __version__)
        self.assertTrue(payload["output"]["written"])
        self.assertEqual(payload["recheck"]["box_issues_after"], 0)
        self.assertEqual(dict(PdfReader(str(out)).metadata or {}), {})

    def test_cli_fix_generic_exit_0_and_refusal_exit_2(self):
        src = make_pdf(self.dir / "coloring.pdf",
                       [{"width_in": 8.75, "height_in": 11.25,
                         "font": "embedded"}])
        out = self.dir / "coloring-fixed.pdf"
        code, stdout, _ = self.run_cli([
            "fix", str(src), "-o", str(out),
            "--profile", "coloring-book"])
        self.assertEqual(code, 0)
        self.assertIn("Fixed copy written", stdout)
        code, _, err = self.run_cli([
            "fix", str(src), "-o", str(src),
            "--profile", "coloring-book", "--force"])
        self.assertEqual(code, 2)
        self.assertIn("never overwrites", err)
        code, stdout, _ = self.run_cli([
            "fix", str(src), "--dry-run",
            "--profile", "coloring-book"])
        self.assertEqual(code, 0)
        self.assertIn("Dry run", stdout)

    def test_cli_check_fix_wrapper(self):
        out = self.dir / "fixed.pdf"
        code, stdout, _ = self.run_cli([
            "check", "--fix", str(self.src), "-o", str(out),
            "--profile", "kdp-paperback", "--trim", "8.5x11",
            "--rtl"])
        self.assertEqual(code, 1)  # re-check page-count error
        self.assertTrue(out.is_file())
        self.assertEqual(boxes(out)[0][0], [9.0, 9.0, 621.0, 801.0])
        # Fix options without --fix are an error, not silently ignored.
        code, _, err = self.run_cli([
            "check", str(self.src), "--title", "Nope"])
        self.assertEqual(code, 2)
        self.assertIn("require --fix", err)
        # Directory / multiple inputs refused for check --fix.
        code, _, _ = self.run_cli([
            "check", "--fix", str(self.src), str(self.src),
            "-o", str(self.dir / "x.pdf")])
        self.assertEqual(code, 2)

    def test_cli_encrypted_input_unencrypted_output(self):
        src = make_pdf(self.dir / "enc.pdf", [dict(KDP_PAGE)],
                       password="secretpw")
        out = self.dir / "enc-fixed.pdf"
        code, stdout, err = self.run_cli([
            "fix", str(src), "-o", str(out),
            "--profile", "kdp-paperback", "--trim", "8.5x11"],
            env={"PRINTGUARD_PDF_PASSWORD": "wrong"})
        self.assertEqual(code, 2)
        self.assertFalse(out.exists())
        code, stdout, _ = self.run_cli([
            "fix", str(src), "-o", str(out),
            "--profile", "kdp-paperback", "--trim", "8.5x11"],
            env={"PRINTGUARD_PDF_PASSWORD": "secretpw"})
        self.assertTrue(out.is_file())
        self.assertFalse(PdfReader(str(out)).is_encrypted)
        self.assertIn("UNENCRYPTED", stdout)


if __name__ == "__main__":
    unittest.main()
