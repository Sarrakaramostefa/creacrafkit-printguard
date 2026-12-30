import tempfile
import unittest
from pathlib import Path

from pdf_factory import make_pdf
from printguard.checker import check_pdf
from printguard.profiles import BUILTIN_PROFILES, Profile


def codes(report):
    return [issue.code for issue in report.issues]


class CheckerTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()


class TestStructure(CheckerTestCase):
    def test_valid_pdf_passes_generic_profile(self):
        path = make_pdf(self.dir / "ok.pdf", [{}])
        report = check_pdf(path, BUILTIN_PROFILES["generic"])
        self.assertEqual(report.status, "pass")
        self.assertEqual(report.page_count, 1)
        size = report.pages[0]["size"]
        self.assertAlmostEqual(size["width_in"], 8.5)
        self.assertAlmostEqual(size["height_mm"], 279.4)

    def test_not_a_pdf(self):
        path = self.dir / "notes.pdf"
        path.write_text("this is plain text, not a pdf", encoding="utf-8")
        report = check_pdf(path, BUILTIN_PROFILES["generic"])
        self.assertEqual(report.status, "fail")
        self.assertIn("not_a_pdf", codes(report))

    def test_corrupt_pdf(self):
        path = self.dir / "broken.pdf"
        path.write_bytes(b"%PDF-1.7\n" + b"garbage" * 100)
        report = check_pdf(path, BUILTIN_PROFILES["generic"])
        self.assertEqual(report.status, "fail")
        self.assertIn("corrupt_pdf", codes(report))

    def test_empty_file(self):
        path = self.dir / "empty.pdf"
        path.write_bytes(b"")
        report = check_pdf(path, BUILTIN_PROFILES["generic"])
        self.assertIn("empty_file", codes(report))

    def test_encrypted_pdf(self):
        path = make_pdf(self.dir / "secret.pdf", [{}], password="hunter2")
        report = check_pdf(path, BUILTIN_PROFILES["generic"])
        self.assertTrue(report.encrypted)
        self.assertIn("encrypted_pdf", codes(report))
        self.assertEqual(report.status, "fail")

    def test_encrypted_pdf_with_password(self):
        path = make_pdf(self.dir / "secret.pdf", [{}], password="hunter2")
        report = check_pdf(path, BUILTIN_PROFILES["generic"],
                           password="hunter2")
        self.assertEqual(report.page_count, 1)
        self.assertIn("encrypted_pdf_opened", codes(report))

    def test_file_size_limit(self):
        path = make_pdf(self.dir / "ok.pdf", [{}])
        profile = Profile(max_file_size_mb=0.000001)
        report = check_pdf(path, profile)
        self.assertIn("file_too_large", codes(report))

    def test_page_limit(self):
        path = make_pdf(self.dir / "many.pdf", [{}, {}, {}])
        report = check_pdf(path, Profile(max_pages=2))
        self.assertIn("too_many_pages", codes(report))
        self.assertEqual(len(report.pages), 2)


class TestSizesAndBoxes(CheckerTestCase):
    def test_trim_mismatch(self):
        path = make_pdf(self.dir / "a.pdf",
                        [{"width_in": 6, "height_in": 9}])
        report = check_pdf(path, BUILTIN_PROFILES["coloring-book"])
        self.assertIn("trim_size_mismatch", codes(report))
        self.assertEqual(report.status, "fail")

    def test_trim_within_tolerance(self):
        path = make_pdf(self.dir / "a.pdf",
                        [{"width_in": 8.51, "height_in": 11.0}])
        profile = Profile(trim_width_in=8.5, trim_height_in=11.0,
                          tolerance_in=0.02)
        report = check_pdf(path, profile)
        self.assertNotIn("trim_size_mismatch", codes(report))

    def test_mixed_page_sizes(self):
        path = make_pdf(self.dir / "mixed.pdf", [
            {"width_in": 8.5, "height_in": 11},
            {"width_in": 6, "height_in": 9},
        ])
        report = check_pdf(path, BUILTIN_PROFILES["generic"])
        self.assertIn("mixed_page_sizes", codes(report))
        self.assertEqual(report.status, "fail")

    def test_missing_bleedbox_warning_and_error(self):
        path = make_pdf(self.dir / "a.pdf", [{}])
        warn = check_pdf(path, BUILTIN_PROFILES["coloring-book"])
        issue = next(i for i in warn.issues if i.code == "missing_bleedbox")
        self.assertEqual(issue.severity, "warning")
        err = check_pdf(path, BUILTIN_PROFILES["cover"])
        issue = next(i for i in err.issues if i.code == "missing_bleedbox")
        self.assertEqual(issue.severity, "error")

    def test_sufficient_bleed(self):
        # Media 8.75x11.25, trim inset 0.125 -> trim 8.5x11, bleed 0.125.
        path = make_pdf(self.dir / "bleed.pdf", [{
            "width_in": 8.75, "height_in": 11.25,
            "trim_inset_in": 0.125, "bleed_box": True,
        }])
        report = check_pdf(path, BUILTIN_PROFILES["coloring-book"])
        self.assertNotIn("missing_bleedbox", codes(report))
        self.assertNotIn("insufficient_bleed", codes(report))
        self.assertNotIn("trim_size_mismatch", codes(report))
        self.assertEqual(report.pages[0]["size_source"], "trim_box")

    def test_insufficient_bleed(self):
        path = make_pdf(self.dir / "bleed.pdf", [{
            "width_in": 8.6, "height_in": 11.1,
            "trim_inset_in": 0.05, "bleed_box": True,
        }])
        report = check_pdf(path, BUILTIN_PROFILES["coloring-book"])
        self.assertIn("insufficient_bleed", codes(report))

    def test_boxes_reported(self):
        path = make_pdf(self.dir / "a.pdf", [{"trim_inset_in": 0.125,
                                              "bleed_box": True}])
        report = check_pdf(path, BUILTIN_PROFILES["generic"])
        boxes = report.pages[0]["boxes"]
        self.assertIsNotNone(boxes["media"])
        self.assertIsNotNone(boxes["trim"])
        self.assertIsNotNone(boxes["bleed"])
        self.assertIsNone(boxes["art"])


class TestFontsAndImages(CheckerTestCase):
    def test_embedded_font_confirmed(self):
        path = make_pdf(self.dir / "f.pdf", [{"font": "embedded"}])
        report = check_pdf(path, BUILTIN_PROFILES["generic"])
        self.assertEqual(len(report.fonts), 1)
        self.assertTrue(report.fonts[0]["embedded"])
        self.assertEqual(report.fonts[0]["embedding_certainty"], "confirmed")
        self.assertTrue(report.fonts[0]["subset"])
        self.assertNotIn("font_not_embedded", codes(report))

    def test_font_not_embedded_is_error(self):
        path = make_pdf(self.dir / "f.pdf", [{"font": "not-embedded"}])
        report = check_pdf(path, BUILTIN_PROFILES["generic"])
        self.assertFalse(report.fonts[0]["embedded"])
        self.assertIn("font_not_embedded", codes(report))
        self.assertEqual(report.status, "fail")

    def test_standard_font_not_embedded_is_warning(self):
        path = make_pdf(self.dir / "f.pdf", [{"font": "standard"}])
        report = check_pdf(path, BUILTIN_PROFILES["generic"])
        self.assertIn("standard_font_not_embedded", codes(report))
        self.assertEqual(report.status, "warn")

    def test_font_embedding_unknown(self):
        path = make_pdf(self.dir / "f.pdf", [{"font": "unknown"}])
        report = check_pdf(path, BUILTIN_PROFILES["generic"])
        self.assertIsNone(report.fonts[0]["embedded"])
        self.assertIn("font_embedding_unknown", codes(report))

    def test_image_effective_dpi_computed(self):
        # 600x600 px placed at 2x2 in -> 300 DPI.
        path = make_pdf(self.dir / "i.pdf", [{
            "image_px": (600, 600), "image_display_in": (2.0, 2.0),
        }])
        report = check_pdf(path, BUILTIN_PROFILES["coloring-book"])
        self.assertEqual(len(report.images), 1)
        self.assertAlmostEqual(report.images[0]["effective_dpi"], 300.0)
        self.assertEqual(report.images[0]["dpi_certainty"],
                         "computed_from_placement_matrix")
        self.assertNotIn("low_image_dpi", codes(report))

    def test_low_image_dpi_warning(self):
        # 100x100 px placed at 2x2 in -> 50 DPI.
        path = make_pdf(self.dir / "i.pdf", [{
            "image_px": (100, 100), "image_display_in": (2.0, 2.0),
        }])
        report = check_pdf(path, BUILTIN_PROFILES["coloring-book"])
        self.assertIn("low_image_dpi", codes(report))

    def test_unplaced_image_dpi_unknown_not_fabricated(self):
        path = make_pdf(self.dir / "i.pdf", [{
            "image_px": (600, 600), "place_image": False,
        }])
        report = check_pdf(path, BUILTIN_PROFILES["generic"])
        self.assertEqual(len(report.images), 1)
        self.assertIsNone(report.images[0]["effective_dpi"])
        self.assertIn("image_dpi_unknown", codes(report))


if __name__ == "__main__":
    unittest.main()
