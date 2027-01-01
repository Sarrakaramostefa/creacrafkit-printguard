import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from pdf_factory import make_pdf
from printguard.cli import main, parse_trim
from printguard.profiles import ProfileError, load_profile, profile_from_dict


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()


class TestExitCodes(CliTestCase):
    def test_pass_exit_0(self):
        path = make_pdf(self.dir / "ok.pdf", [{}])
        code, out, _ = self.run_cli(["check", str(path)])
        self.assertEqual(code, 0)
        self.assertIn("PASS", out)

    def test_check_errors_exit_1(self):
        path = make_pdf(self.dir / "small.pdf",
                        [{"width_in": 6, "height_in": 9}])
        code, _, _ = self.run_cli(
            ["check", "--profile", "coloring-book", str(path)])
        self.assertEqual(code, 1)

    def test_missing_input_exit_2(self):
        code, _, err = self.run_cli(["check", str(self.dir / "nope.pdf")])
        self.assertEqual(code, 2)
        self.assertIn("not found", err)

    def test_unknown_profile_exit_2(self):
        path = make_pdf(self.dir / "ok.pdf", [{}])
        code, _, _ = self.run_cli(
            ["check", "--profile", "does-not-exist", str(path)])
        self.assertEqual(code, 2)

    def test_no_command_exit_2(self):
        code, _, _ = self.run_cli([])
        self.assertEqual(code, 2)

    def test_strict_warnings(self):
        path = make_pdf(self.dir / "f.pdf", [{"font": "standard"}])
        code, _, _ = self.run_cli(["check", str(path)])
        self.assertEqual(code, 0)
        code, _, _ = self.run_cli(["check", "--strict-warnings", str(path)])
        self.assertEqual(code, 1)


class TestBatchAndFormats(CliTestCase):
    def test_batch_directory(self):
        make_pdf(self.dir / "a.pdf", [{}])
        make_pdf(self.dir / "b.pdf", [{}])
        (self.dir / "ignore.txt").write_text("x", encoding="utf-8")
        code, out, _ = self.run_cli(
            ["check", "--format", "json", str(self.dir)])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["file_count"], 2)
        self.assertEqual(payload["status"], "pass")
        self.assertEqual(payload["schema_version"], 1)

    def test_batch_multiple_files_one_bad(self):
        good = make_pdf(self.dir / "good.pdf", [{}])
        bad = self.dir / "bad.pdf"
        bad.write_text("not a pdf", encoding="utf-8")
        code, out, _ = self.run_cli(
            ["check", "--format", "json", str(good), str(bad)])
        self.assertEqual(code, 1)
        payload = json.loads(out)
        statuses = {f["file"]: f["status"] for f in payload["files"]}
        self.assertEqual(statuses["good.pdf"], "pass")
        self.assertEqual(statuses["bad.pdf"], "fail")

    def test_json_report_structure(self):
        path = make_pdf(self.dir / "ok.pdf",
                        [{"font": "embedded", "image_px": (300, 300)}])
        code, out, _ = self.run_cli(["check", "--format", "json", str(path)])
        payload = json.loads(out)
        file_entry = payload["files"][0]
        self.assertEqual(file_entry["page_count"], 1)
        self.assertEqual(file_entry["pages"][0]["size"]["width_in"], 8.5)
        self.assertTrue(file_entry["fonts"][0]["embedded"])
        self.assertEqual(file_entry["images"][0]["effective_dpi"], 300.0)

    def test_html_report_escapes_filename(self):
        # Windows does not permit angle brackets in filenames. Exercise
        # the same untrusted report field on every platform.
        from printguard.checker import FileReport
        from printguard.report import render_html
        report = FileReport(file="<script>alert(1).pdf")
        out = render_html([report], load_profile("generic"))
        self.assertNotIn("<script>alert(1)", out)
        self.assertIn("&lt;script&gt;alert(1)", out)
        # Also verify the real CLI path with a portable Unicode filename.
        path = make_pdf(self.dir / "café & book.pdf", [{}])
        code, out, _ = self.run_cli(["check", "--format", "html", str(path)])
        self.assertEqual(code, 0)
        self.assertIn("café &amp; book.pdf", out)

    def test_output_file(self):
        path = make_pdf(self.dir / "ok.pdf", [{}])
        target = self.dir / "report.json"
        code, out, _ = self.run_cli(
            ["check", "--format", "json", "-o", str(target), str(path)])
        self.assertEqual(code, 0)
        self.assertEqual(out, "")
        self.assertEqual(json.loads(target.read_text())["status"], "pass")

    def test_profiles_command(self):
        code, out, _ = self.run_cli(["profiles"])
        self.assertEqual(code, 0)
        for name in ("interior-bw", "coloring-book", "cover"):
            self.assertIn(name, out)


class TestProfiles(CliTestCase):
    def test_custom_json_profile(self):
        profile_path = self.dir / "my.json"
        profile_path.write_text(json.dumps({
            "name": "a4-activity",
            "trim_width_in": 8.27, "trim_height_in": 11.69,
            "bleed_in": 0.125, "min_image_dpi": 300,
        }), encoding="utf-8")
        path = make_pdf(self.dir / "a4.pdf",
                        [{"width_in": 8.27, "height_in": 11.69}])
        code, out, _ = self.run_cli(
            ["check", "--profile", str(profile_path),
             "--format", "json", str(path)])
        payload = json.loads(out)
        self.assertEqual(payload["profile"]["name"], "a4-activity")
        codes = [i["code"] for i in payload["files"][0]["issues"]]
        self.assertNotIn("trim_size_mismatch", codes)

    def test_invalid_profile_rejected(self):
        with self.assertRaises(ProfileError):
            profile_from_dict({"trim_width_in": 8.5})  # height missing
        with self.assertRaises(ProfileError):
            profile_from_dict({"nonsense_key": 1})
        with self.assertRaises(ProfileError):
            profile_from_dict({"bleed_in": "lots"})
        with self.assertRaises(ProfileError):
            load_profile("no-such-profile")

    def test_trim_override_and_mm_parsing(self):
        self.assertEqual(parse_trim("8.5x11"), (8.5, 11.0))
        width, height = parse_trim("216x279mm")
        self.assertAlmostEqual(width, 216 / 25.4)
        self.assertAlmostEqual(height, 279 / 25.4)
        path = make_pdf(self.dir / "ok.pdf", [{}])
        code, _, _ = self.run_cli(
            ["check", "--trim", "6x9", str(path)])
        self.assertEqual(code, 1)  # 8.5x11 does not match 6x9


if __name__ == "__main__":
    unittest.main()
