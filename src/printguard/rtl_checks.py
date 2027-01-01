"""Arabic / right-to-left (RTL) checks (v0.7.0).

What is verified, and what is heuristic
----------------------------------------
KDP language support, verified 2027-01-01 against KDP's official help:

- Book Supported Languages
  (https://kdp.amazon.com/en_US/help/topic/G200673300): Arabic is
  listed as "(eBook only)"; content uploaded in an eBook-only
  language cannot be converted into a paperback; standard color
  distribution for RTL paperbacks is limited to Amazon.co.jp.
- Arabic (https://kdp.amazon.com/en_US/help/topic/GUQT4C8J6RR6V8TY):
  "Paperback publishing for the Arabic language isn't currently
  available." Arabic eBooks are welcomed, must be set right-to-left
  (files set left-to-right are rejected), should be reflowable text,
  and should be reviewed in Kindle Previewer.
- Save Your Manuscript File
  (https://kdp.amazon.com/en_US/help/topic/G202145060): KDP only
  supports RTL *paperback* printing in Hebrew, Yiddish and Japanese
  (standard color option not available for those languages); embed
  all fonts, fully embedded rather than subsets recommended;
  submitted files should not contain metadata (among other things).
- Fix Paperback and Hardcover Formatting Issues
  (https://kdp.amazon.com/en_US/help/topic/G201834260/): in RTL
  books odd page numbers are on left pages and even numbers on
  right pages (the reverse of LTR), so the gutter is on the right
  of odd pages and the left of even pages.

Consequences for this module: the ``kdp-paperback-rtl`` profile is
for the RTL paperback languages KDP actually supports (Hebrew,
Yiddish, Japanese) -- it is *not* an Arabic paperback route, because
KDP does not offer one. Arabic detection is still useful for other
printers, for eBook preparation, and as a warning when Arabic text
is checked against a KDP paperback profile. No KDP page found on
2027-01-01 states a Print Previewer limitation specific to RTL or
Arabic paperbacks (there is no Arabic paperback to preview), so
none is claimed here.

Unicode facts: the Arabic block is U+0600-U+06FF, with Arabic
Supplement U+0750-U+077F, Arabic Extended-B U+0870-U+089F and
Arabic Extended-A U+08A0-U+08FF. Arabic Presentation Forms-A
(U+FB50-U+FDFF) and Presentation Forms-B (U+FE70-U+FEFF) encode
contextual/compatibility forms for legacy encodings; they are not
needed for coding text and break search, copy/paste and re-shaping
when they appear as extracted text. U+FEFF (byte order mark /
zero-width no-break space) sits inside the Forms-B range but is not
a letter form, so it is excluded from the presentation-form count.

Honesty limits: text comes from pypdf ``extract_text`` (ToUnicode
maps and encodings), so counts describe the *extractable* text, not
the rendered glyphs. Arabic rendered as outlines/images, or text
without a usable ToUnicode map, is invisible here. Extraction order
is not reading order (extractors commonly reverse RTL runs), so
page order / reading order cannot be proved from a PDF this way;
only first/last-page Arabic presence is reported, as information.
Font checks reuse the embedding verdicts from checker.py; whether
an embedded font actually contains Arabic glyphs, and whether
shaping (joining, ligatures, bidi) is correct, is not verified.
Catalog ``/Lang`` and ``/ViewerPreferences /Direction /R2L`` are
screen/accessibility metadata: most print PDFs omit them and print
providers ignore them (KDP even asks for no metadata), so their
absence is reported as heuristic information, never as a provider
rule.
"""

from __future__ import annotations

from typing import Any, Optional

# (first, last) inclusive code-point ranges.
ARABIC_RANGES = (
    (0x0600, 0x06FF),  # Arabic
    (0x0750, 0x077F),  # Arabic Supplement
    (0x0870, 0x089F),  # Arabic Extended-B
    (0x08A0, 0x08FF),  # Arabic Extended-A
)
PRESENTATION_RANGES = (
    (0xFB50, 0xFDFF),  # Arabic Presentation Forms-A
    (0xFE70, 0xFEFF),  # Arabic Presentation Forms-B (U+FEFF excluded)
)
HEBREW_RANGE = (0x0590, 0x05FF)

KDP_LANGUAGES_SOURCE_URL = (
    "https://kdp.amazon.com/en_US/help/topic/G200673300")
KDP_ARABIC_SOURCE_URL = (
    "https://kdp.amazon.com/en_US/help/topic/GUQT4C8J6RR6V8TY")
KDP_MANUSCRIPT_SOURCE_URL = (
    "https://kdp.amazon.com/en_US/help/topic/G202145060")
KDP_FIXES_SOURCE_URL = (
    "https://kdp.amazon.com/en_US/help/topic/G201834260/")
KDP_SOURCE_CHECKED = "2027-01-01"

# Cooperative cap: counting stops after this many extracted
# characters per page and the page is marked truncated/partial
# instead of presenting a partial count as complete.
MAX_TEXT_CHARS_PER_PAGE = 1_000_000


def _in_ranges(code: int, ranges: tuple) -> bool:
    return any(first <= code <= last for first, last in ranges)


def count_script_chars(text: str) -> dict:
    """Count Arabic / presentation-form / Hebrew chars in ``text``."""
    arabic = presentation = hebrew = 0
    for char in text:
        code = ord(char)
        if code == 0xFEFF:
            continue  # BOM / ZWNBSP, not a presentation-form letter
        if _in_ranges(code, PRESENTATION_RANGES):
            presentation += 1
        elif _in_ranges(code, ARABIC_RANGES):
            arabic += 1
        elif HEBREW_RANGE[0] <= code <= HEBREW_RANGE[1]:
            hebrew += 1
    return {
        "arabic_chars": arabic,
        "presentation_form_chars": presentation,
        "hebrew_chars": hebrew,
        "text_chars": len(text),
    }


def catalog_metadata(reader: Any) -> dict:
    """Catalog /Lang and /ViewerPreferences /Direction, if present."""
    lang: Optional[str] = None
    direction: Optional[str] = None
    try:
        root = reader.trailer["/Root"].get_object()
        raw_lang = root.get("/Lang")
        if raw_lang is not None:
            lang = str(raw_lang).strip() or None
        prefs = root.get("/ViewerPreferences")
        if prefs is not None:
            raw_direction = prefs.get_object().get("/Direction")
            if raw_direction is not None:
                direction = str(raw_direction).lstrip("/") or None
    except Exception:
        pass
    return {
        "catalog_lang": lang,
        "lang_is_arabic": bool(
            lang and lang.lower().replace("_", "-").split("-")[0] == "ar"),
        "viewer_direction": direction,
        "direction_is_r2l": direction == "R2L",
    }


def analyze(reader: Any, pages: list, fonts: list, *,
            rtl: bool, provider: Optional[str]) -> tuple:
    """Arabic/RTL analysis; return (summary dict, issue tuples).

    Issue tuples are (code, severity, message, page, details), the
    same shape color_checks.finalize returns. Arabic detection always
    runs (presentation forms and Arabic-in-a-KDP-paperback are
    defects regardless of pagination); ``rtl`` additionally enables
    the metadata expectation and page-order information, and (in
    checker/geometry) reverses the gutter side.
    """
    per_page: list = []
    failed_pages: list = []
    truncated_pages: list = []
    totals = {"arabic_chars": 0, "presentation_form_chars": 0,
              "hebrew_chars": 0, "text_chars": 0}
    for index, page in enumerate(pages):
        page_no = index + 1
        status = "ok"
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
            status = "failed"
            failed_pages.append(page_no)
        if len(text) > MAX_TEXT_CHARS_PER_PAGE:
            text = text[:MAX_TEXT_CHARS_PER_PAGE]
            status = "truncated"
            truncated_pages.append(page_no)
        counts = count_script_chars(text)
        for key in totals:
            totals[key] += counts[key]
        per_page.append({"page": page_no, "extraction": status,
                         **counts})

    arabic_pages = [p["page"] for p in per_page
                    if p["arabic_chars"] + p["presentation_form_chars"] > 0]
    presentation_pages = [p["page"] for p in per_page
                          if p["presentation_form_chars"] > 0]
    metadata = catalog_metadata(reader)

    # Fonts declared on pages that contain Arabic text, reusing the
    # embedding verdicts already computed by checker.py.
    arabic_page_set = set(arabic_pages)
    fonts_on_arabic_pages = []
    for font in fonts:
        pages_used = sorted(arabic_page_set.intersection(font["pages"]))
        if pages_used:
            fonts_on_arabic_pages.append({
                "name": font["name"],
                "embedded": font["embedded"],
                "embedding_certainty": font["embedding_certainty"],
                "standard_14": font["standard_14"],
                "pages": pages_used,
            })

    first_arabic = bool(per_page) and (
        per_page[0]["arabic_chars"]
        + per_page[0]["presentation_form_chars"] > 0)
    last_arabic = bool(per_page) and (
        per_page[-1]["arabic_chars"]
        + per_page[-1]["presentation_form_chars"] > 0)
    arabic_total = totals["arabic_chars"] + totals["presentation_form_chars"]
    share = (round(arabic_total / totals["text_chars"], 4)
             if totals["text_chars"] else 0.0)

    summary = {
        "enabled": True,
        "rtl": rtl,
        "reading_direction": "rtl" if rtl else "ltr",
        "arabic_chars": totals["arabic_chars"],
        "presentation_form_chars": totals["presentation_form_chars"],
        "hebrew_chars": totals["hebrew_chars"],
        "text_chars": totals["text_chars"],
        "arabic_share_of_text": share,
        "arabic_pages": arabic_pages,
        "presentation_form_pages": presentation_pages,
        "per_page": per_page,
        "first_page_arabic": first_arabic,
        "last_page_arabic": last_arabic,
        "metadata": metadata,
        "fonts_on_arabic_pages": fonts_on_arabic_pages,
        "extraction_failed_pages": failed_pages,
        "extraction_truncated_pages": truncated_pages,
        "partial": bool(failed_pages or truncated_pages),
        "kdp_arabic_basis": {
            "arabic_paperback_supported": False,
            "arabic_ebook_only": True,
            "rtl_paperback_languages": ["Hebrew", "Yiddish", "Japanese"],
            "source_url": KDP_ARABIC_SOURCE_URL,
            "languages_source_url": KDP_LANGUAGES_SOURCE_URL,
            "manuscript_source_url": KDP_MANUSCRIPT_SOURCE_URL,
            "source_checked": KDP_SOURCE_CHECKED,
        },
        "notes": [
            "Counts describe extractable text (pypdf extract_text / "
            "ToUnicode), not rendered glyphs; Arabic set as outlines "
            "or images, or without a usable ToUnicode map, is not "
            "counted.",
            "Extraction order is not reading order, so page/reading "
            "order cannot be proved from the PDF; first/last-page "
            "Arabic presence is information only.",
            "Font embedding status is reported for fonts on Arabic "
            "pages; Arabic glyph coverage and shaping correctness "
            "are not verified.",
        ],
    }

    issues: list = []
    if totals["presentation_form_chars"]:
        issues.append((
            "arabic_presentation_forms", "warning",
            "%d Arabic presentation-form character(s) (U+FB50-FDFF / "
            "U+FE70-FEFF, compatibility contextual forms) in "
            "extractable text on page(s) %s. Presentation forms "
            "break search, copy/paste and re-shaping; export with "
            "normal Arabic code points (U+0600-06FF etc.) and let "
            "the layout engine shape them. Heuristic text-quality "
            "check, not a provider rule."
            % (totals["presentation_form_chars"],
               ", ".join(str(p) for p in presentation_pages[:20])),
            None,
            {"count": totals["presentation_form_chars"],
             "pages": presentation_pages,
             "rule_basis": "heuristic"}))
    if arabic_pages:
        unembedded = [f for f in fonts_on_arabic_pages
                      if f["embedded"] is not True]
        if not fonts_on_arabic_pages:
            issues.append((
                "arabic_font_not_embedded", "warning",
                "Arabic text was extracted from page(s) %s but no "
                "font is declared in those pages' resources, so no "
                "embedded Arabic font could be confirmed; the text "
                "may not render/print as intended. Embed the Arabic "
                "font (KDP: embed all fonts, fully rather than as "
                "subsets, verified %s, %s)."
                % (", ".join(str(p) for p in arabic_pages[:20]),
                   KDP_SOURCE_CHECKED, KDP_MANUSCRIPT_SOURCE_URL),
                None,
                {"pages": arabic_pages, "fonts": [],
                 "rule_basis": "heuristic",
                 "source_url": KDP_MANUSCRIPT_SOURCE_URL,
                 "source_checked": KDP_SOURCE_CHECKED}))
        elif unembedded:
            names = ", ".join(
                "%s (%s)" % (f["name"],
                             "not embedded" if f["embedded"] is False
                             else "embedding unconfirmed")
                for f in unembedded)
            issues.append((
                "arabic_font_not_embedded", "warning",
                "Arabic text on page(s) %s; font(s) declared on "
                "those pages without confirmed embedding: %s. "
                "A non-embedded font may "
                "be substituted at print time and Arabic shaping/"
                "glyphs may be lost. Embed the Arabic font (KDP: "
                "embed all fonts, fully rather than as subsets, "
                "verified %s, %s). Glyph coverage itself is not "
                "verified by PrintGuard."
                % (", ".join(str(p) for p in arabic_pages[:20]), names,
                   KDP_SOURCE_CHECKED, KDP_MANUSCRIPT_SOURCE_URL),
                None,
                {"pages": arabic_pages, "fonts": unembedded,
                 "rule_basis": "heuristic",
                 "source_url": KDP_MANUSCRIPT_SOURCE_URL,
                 "source_checked": KDP_SOURCE_CHECKED}))
    if arabic_total and provider in ("kdp-interior", "kdp-cover",
                                     "kdp-hardcover",
                                     "kdp-hardcover-cover"):
        issues.append((
            "arabic_kdp_paperback_unsupported", "warning",
            "Arabic text detected (%d character(s), %.0f%% of "
            "extractable text) in a KDP print profile. KDP "
            "lists Arabic as eBook only and states paperback "
            "publishing for Arabic isn't currently available; RTL "
            "paperback printing is supported only in Hebrew, "
            "Yiddish and Japanese (verified %s, %s and %s). If this "
            "book's language is Arabic, it cannot be published as a "
            "KDP paperback/hardcover as things stand (hardcover RTL "
            "for Hebrew/Yiddish also isn't currently available) -- "
            "use the Arabic eBook "
            "route or another printer. Incidental Arabic inside a "
            "supported-language book is a different case; verify "
            "the language selected at title setup."
            % (arabic_total, share * 100, KDP_SOURCE_CHECKED,
               KDP_ARABIC_SOURCE_URL, KDP_MANUSCRIPT_SOURCE_URL),
            None,
            {"arabic_chars": arabic_total,
             "arabic_share_of_text": share,
             "pages": arabic_pages,
             "rule_basis": "kdp",
             "source_url": KDP_ARABIC_SOURCE_URL,
             "languages_source_url": KDP_LANGUAGES_SOURCE_URL,
             "manuscript_source_url": KDP_MANUSCRIPT_SOURCE_URL,
             "source_checked": KDP_SOURCE_CHECKED}))
    elif arabic_total and not rtl:
        issues.append((
            "arabic_text_detected", "info",
            "Arabic text detected on page(s) %s (%d character(s)). "
            "If this is a right-to-left book, re-run with --rtl so "
            "the gutter side, bleed edges and pagination "
            "expectations are reversed (odd pages left-hand, "
            "gutter on the right)."
            % (", ".join(str(p) for p in arabic_pages[:20]),
               arabic_total),
            None,
            {"arabic_chars": arabic_total, "pages": arabic_pages,
             "rule_basis": "heuristic"}))
    if rtl:
        missing = []
        if not metadata["direction_is_r2l"]:
            missing.append("ViewerPreferences Direction R2L")
        if arabic_total and not metadata["lang_is_arabic"]:
            missing.append("catalog /Lang ar*")
        elif metadata["catalog_lang"] is None:
            missing.append("catalog /Lang")
        if missing:
            issues.append((
                "rtl_metadata_missing", "info",
                "RTL book without %s. This is screen/accessibility "
                "metadata only: most print PDFs omit it, print "
                "providers ignore it, and KDP asks for no metadata "
                "in submitted files (verified %s, %s), so this is "
                "heuristic information, not a provider rule. Add "
                "it only if your toolchain/readers use it."
                % (" and ".join(missing), KDP_SOURCE_CHECKED,
                   KDP_MANUSCRIPT_SOURCE_URL),
                None,
                {"missing": missing, "metadata": metadata,
                 "rule_basis": "heuristic",
                 "source_url": KDP_MANUSCRIPT_SOURCE_URL,
                 "source_checked": KDP_SOURCE_CHECKED}))
        issues.append((
            "rtl_page_order_info", "info",
            "RTL pagination assumed: odd pages are left-hand pages "
            "(gutter on the right), even pages right-hand (gutter "
            "on the left), matching KDP's RTL pagination guidance "
            "(verified %s, %s). Arabic text present on first page: "
            "%s; on last page: %s. PrintGuard cannot prove page or "
            "reading order from the PDF (extraction order is not "
            "reading order); check the sequence visually."
            % (KDP_SOURCE_CHECKED, KDP_FIXES_SOURCE_URL,
               "yes" if first_arabic else "no",
               "yes" if last_arabic else "no"),
            None,
            {"first_page_arabic": first_arabic,
             "last_page_arabic": last_arabic,
             "arabic_pages": arabic_pages,
             "rule_basis": "heuristic",
             "source_url": KDP_FIXES_SOURCE_URL,
             "source_checked": KDP_SOURCE_CHECKED}))
        if failed_pages or truncated_pages:
            issues.append((
                "rtl_text_extraction_partial", "warning",
                "Text extraction failed or was truncated on page(s) "
                "%s, so Arabic counts for those pages may be "
                "incomplete (text without a usable ToUnicode map "
                "also extracts poorly)."
                % ", ".join(str(p) for p in
                            sorted(set(failed_pages
                                       + truncated_pages))[:20]),
                None,
                {"failed_pages": failed_pages,
                 "truncated_pages": truncated_pages,
                 "rule_basis": "heuristic"}))
    return summary, issues
