"""Read-only feature inventory; fixtures are synthetic and contain no active code."""
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, NameObject, TextStringObject

from printguard.checker import check_pdf
from printguard.document_features import scan_document_features
from printguard.profiles import load_profile


def make_file(tmp_path, name, writer):
    path = tmp_path / name
    with path.open("wb") as output:
        writer.write(output)
    return path


def test_clean_document_has_no_interactive_findings(tmp_path):
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    path = make_file(tmp_path, "clean.pdf", writer)
    result = scan_document_features(PdfReader(path), [])
    assert result["complete"]
    assert result["features"] == []


def test_detect_declarations_without_executing_or_extracting(tmp_path):
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    writer.add_attachment("fixture.txt", b"original test fixture")
    writer.add_metadata({"/GTS_PDFXVersion": "PDF/X-1a:2001"})
    writer._root_object[NameObject("/OpenAction")] = DictionaryObject({
        NameObject("/S"): NameObject("/JavaScript"),
        NameObject("/JS"): TextStringObject(""),
    })
    path = make_file(tmp_path, "features.pdf", writer)
    report = check_pdf(path, load_profile("generic"))
    codes = {issue.code for issue in report.issues}
    assert "pdf_javascript_present" in codes
    assert "pdf_attachments_present" in codes
    assert "pdfx_declaration_present" in codes
    assert not (tmp_path / "fixture.txt").exists()
    assert "pdf_feature_scan_incomplete" not in codes


def test_bounded_scan_reports_incomplete(tmp_path):
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    writer.add_attachment("fixture.txt", b"original test fixture")
    path = make_file(tmp_path, "bounded.pdf", writer)
    reader = PdfReader(path)
    result = scan_document_features(reader, reader.pages, max_objects=1)
    assert not result["complete"]
    assert result["objects_visited"] <= 1
