# Checks reference

Severities: **error** (fails the check, exit 1), **warning** (fails only with
`--strict-warnings`), **info** (for awareness).

## Structure

The bounded document-feature inventory inspects selected catalog, name-tree,
form and page annotation dictionaries without executing actions, fetching links
or extracting attachments. It is not an exhaustive malware scan or validator.

| Additional code | Severity | Meaning |
|---|---|---|
| `pdf_javascript_present` | warning | JavaScript declaration detected |
| `pdf_external_actions_present` | warning | External action declaration |
| `pdf_hyperlinks_present` | info | URI link detected; never fetched |
| `pdf_attachments_present` | warning | Embedded/attached file declaration |
| `pdf_forms_present`, `pdf_xfa_present` | warning | Interactive form declarations |
| `pdf_multimedia_present`, `pdf_portfolio_present` | warning | Interactive media/portfolio declaration |
| `pdf_feature_scan_incomplete` | warning | Bounded feature inventory did not finish |
| `pdfx_declaration_present` | info | Document-info PDF/X declaration only; not conformance |
| `kdp_paperback_page_limit`, `kdp_paperback_paper_unavailable` | error | KDP paperback paper/trim count or availability |
| `kdp_hardcover_trim_unavailable`, `kdp_hardcover_paper_unavailable` | error | KDP hardcover configuration unavailable |
| `kdp_trim_limits_unverified` | info | Only global paper limits checked for unknown trim |


| Code | Severity | Meaning |
|---|---|---|
| `not_a_pdf` | error | No `%PDF-` header found |
| `corrupt_pdf` | error | PDF structure/page tree could not be parsed |
| `empty_file` | error | Zero-byte file |
| `unreadable_file` | error | File cannot be read |
| `encrypted_pdf` | error | Password-protected and not opened |
| `encrypted_pdf_opened` | warning | Encrypted, but opened (empty/supplied password) |
| `file_too_large` | error | Above `--max-file-size-mb`; not parsed |
| `too_many_pages` | error | Above `--max-pages`; extra pages not inspected |
| `too_few_pages` | error | Below profile/provider minimum (KDP paperback 24, hardcover 75, IngramSpark 18) |
| `too_many_pages_provider` | error | Above provider maximum (`provider_max_pages`; KDP hardcover 550) |
| `odd_page_count` | warning | Odd count where an even/divisible-by-two count is required |
| `cover_not_single_page` | error | Hardcover/IngramSpark cover file is not a single PDF page |
| `cover_size_not_verified` | info | Exact cover size/spine not verified (no published formula; use provider template) |
| `ingramspark_spine_text_not_allowed` | error | IngramSpark paperback spine text below 48 pages |
| `ingramspark_final_page_not_blank` | warning | IngramSpark interior final page is not blank (heuristic detection) |
| `ingramspark_final_page_blank` | info | IngramSpark interior final page is blank |
| `ingramspark_margins` | info | IngramSpark recommended margins/bleed summary with source |
| `kdp_margins` | info | KDP minimum margins for the page count, with source |
| `kdp_hardcover_cover_file_large` | warning | KDP hardcover cover above recommended 40 MB |
| `kdp_hardcover_spine_text_not_verified` | info | Hardcover spine-text eligibility not verified from KDP help |
| `ingramspark_cover_inputs_missing` | warning | Spine-text check needs `--page-count` |
| `no_pages` | error | PDF contains no pages |
| `resource_limit_reached` | warning | Cooperative inventory budget exhausted; font/image list may be incomplete |

## Pages and boxes

| Code | Severity | Meaning |
|---|---|---|
| `missing_mediabox` | error | Page size cannot be determined |
| `invalid_page_size` | error | Page size is zero or negative |
| `missing_trimbox` | info | No TrimBox; MediaBox used as size proxy |
| `trim_size_mismatch` | error | Page size ≠ target trim within tolerance |
| `mixed_page_sizes` | error/warning | Pages differ in size (warning if profile allows) |
| `missing_bleedbox` | warning/error | Bleed expected but no BleedBox (error if profile requires it) |
| `insufficient_bleed` | warning/error | Bleed margin < required on some side |

Page size is taken from the TrimBox when present, otherwise the CropBox,
otherwise the MediaBox (`size_source` in the JSON report says which:
`trim_box`, `crop_box_proxy`, or `media_box_proxy`). Rotation and
`/UserUnit` scaling are accounted for. Bleed margins are capped at the
actual page extent: a BleedBox drawn beyond the MediaBox/CropBox does not
create printable bleed area.

## Fonts

| Code | Severity | Meaning |
|---|---|---|
| `font_not_embedded` | error/warning | Font has a descriptor but no embedded font file |
| `standard_font_not_embedded` | warning/info | PDF standard-14 font without embedding |
| `font_embedding_unknown` | warning | No inspectable descriptor; verify manually |

Each font entry carries `embedded` (`true`/`false`/`null`) and
`embedding_certainty` (`confirmed` when a FontDescriptor was inspected,
`heuristic` otherwise).

## Images

| Code | Severity | Meaning |
|---|---|---|
| `low_image_dpi` | warning | Effective DPI below profile minimum |
| `image_dpi_unknown` | info | No modelled placement; DPI not computed |

Effective DPI = pixel dimension ÷ displayed size in inches, where displayed
size comes from the transformation matrix at the image's `Do` operator
(including nested Form XObjects). See [limitations.md](limitations.md).

## KDP (v0.2.0)

| Code | Severity | Meaning |
|---|---|---|
| `too_few_pages` | error | Below profile minimum (KDP interior: 24) |
| `odd_page_count` | warning | KDP rounds up to an even count |
| `kdp_margins` | info | Required gutter/outside margins for the page count |
| `kdp_cover_expected` | info | Expected full cover size and spine width |
| `kdp_cover_size_mismatch` | error | Cover page size != expected wraparound size |
| `kdp_spine_text_not_allowed` | error | Spine text with fewer than 79 pages |
| `kdp_cover_inputs_missing` | warning | Trim/page-count not supplied for cover check |

## Content geometry (v0.4.0)

Painted content (text, placed images, filled/stroked paths, nested Form
XObjects) is measured against the trim box. Per-page detail, including
content bounding boxes and distances to each trim edge in mm, is in the
JSON report under `pages[].content_geometry`. On by default for
`kdp-paperback`; opt in elsewhere with `--content-geometry`
(`--no-content-geometry` disables). Left-to-right books are assumed:
odd pages are right-hand (gutter on the left), even pages left-hand.

| Code | Severity | Meaning |
|---|---|---|
| `content_crosses_trim` | error/warning | Element crosses a trim edge without reaching the bleed edge (error when text crosses: KDP does not allow text to bleed) |
| `content_too_close_to_trim` | warning | Content inside the safe (top/bottom/outside) margin |
| `content_in_gutter_margin` | warning | Content inside the gutter (inside) margin |
| `content_full_bleed_background` | info | Background reaching the bleed edge; exempt from margin findings |
| `content_geometry_unreadable` | warning | Content stream unparseable; geometry not measured on that page |
| `content_geometry_resource_limit` | warning | Per-page operator/element budget exhausted; results partial |

KDP rules, verified 2027-01-01 against KDP's official help
(<https://kdp.amazon.com/en_US/help/topic/GVBQ3CMEQW3W2VL6> and
<https://kdp.amazon.com/en_US/help/topic/G201834260/>): bleed objects
extend 0.125 in past the trim line on the top, bottom and outside
edges; top/bottom/outside margins are at least 0.25 in without bleed
and 0.375 in with bleed; the gutter margin is 0.375-0.875 in by page
count; text must appear within the margins and may not bleed,
including invisible characters and spaces. For non-KDP profiles the
default margins (0.375 in safe with bleed, 0.25 in without, 0.375 in
gutter) are heuristics, labelled `rule_basis: "heuristic"` in the
report — not provider rules. Custom `safe_margin_in` /
`gutter_margin_in` profile values are labelled `"custom"`.

Trim resolution: TrimBox when present; otherwise inferred for
bleed-inclusive KDP interior pages (gutter edge flush, bleed on the
other three edges; `trim_source: inferred_kdp_bleed`, or
`inferred_kdp_bleed_assumed` when no `--trim` was given) and for
generic pages matching trim + bleed on all sides; otherwise the
CropBox/MediaBox proxy. Elements that cross a bleed edge and reach the
bleed edge are clean bleed and exempt on that edge. Margin findings
are warnings because measurement is approximate (see
[limitations.md](limitations.md)); only text crossing the trim edge
itself is an error.

## Page checks (v0.5.0)

Crop marks, white borders, blank-page runs and the single-sided
coloring pattern, measured from the same painted-element bounding
boxes as content geometry. Per-page detail is in the JSON report
under `pages[].page_checks`; the aggregate (blank list, runs, crop /
white-border page lists, single-sided art pages and breaks) is under
the file's `page_checks`. On by default for `kdp-paperback` and
`coloring-book`; opt in elsewhere with `--crop-marks`,
`--blank-pages`, `--white-border`, `--single-sided` (each has a
`--no-...` form). White-border only runs on profiles that expect
bleed.

| Code | Severity | Meaning |
|---|---|---|
| `crop_marks_detected` | error/warning | Thin line segments outside the trim at >= 2 page corners (error only for strong evidence on `kdp-paperback`) |
| `crop_marks_suspected_dimension` | warning | Page size is trim + 0.5 in in both dimensions: probable "crop marks + bleed" export (heuristic) |
| `white_border_suspected` | warning | Substantial art stops short of every bleed edge with a near-uniform white frame; gaps per edge in mm |
| `too_many_consecutive_blank_pages` | error/warning | Blank run over the limit (error on `kdp-paperback`) |
| `blank_pages_summary` | info | Blank page list and longest run |
| `single_sided_pattern_break` | warning | Art on both sides of a leaf under `--single-sided` |
| `single_sided_pattern_ok` | info | Alternating art/blank pattern holds |
| `single_sided_pattern_unconfirmed` | info | Fewer than two art pages measured |

Rule basis, verified 2027-01-01 against KDP's official help
(<https://kdp.amazon.com/en_US/help/topic/G202145060> and
<https://kdp.amazon.com/en_US/help/topic/G201834260/>): submitted
files should not contain crop marks, trim marks or printer's marks;
no more than 4 consecutive blank pages at the beginning or middle of
a manuscript file and/or 10 at the end; bleed content extends
0.125 in past the trim line on the top, bottom and outside edges to
prevent a white border after trimming. Source and check date are
reported in every finding. Detection is heuristic (bounding boxes,
not a renderer): a page is blank when no visible element paints
inside the trim -- invisible, whitespace-only and white-painted
elements do not count, and a folio-only page counts as blank. The
trim + 0.5 in dimension pattern (about 0.25 in added on every side,
as in a Canva PDF Print export with crop marks and bleed) and the
single-sided coloring pattern (art page alternating with a blank
verso so markers do not bleed through; `--single-sided-start PAGE`
skips front matter) are heuristics/recommendations, labelled as
such -- not KDP rules. An intentional white frame around art will
trigger `white_border_suspected`; ignore it in that case.

## Color check (v0.6.0)

Painted color-space inventory plus small-text / thin-line warnings.
Per-file detail is in the JSON report under `color`: families
(`device_gray`, `device_rgb`, `device_cmyk`, `icc_based`,
`separation`, `devicen`, `pattern`, `calibrated_gray`,
`calibrated_rgb`, `lab`, `indexed`, `unknown`) with painted-element
counts, pages and sources (`fill`, `stroke`, `text`, `image`,
`image_unplaced`, `shading`), operator counts, transparency /
overprint, catalog OutputIntents, and small-text / thin-line
aggregates (count, pages, minimum, examples). On by default for
`kdp-paperback`, `kdp-cover` and `coloring-book`; opt in elsewhere
with `--color-check` (`--no-color-check` disables),
`--min-font-pt PT` / `--min-line-pt PT` set thresholds (0 disables;
setting one enables the color check). Profile keys: `color_check`,
`min_font_pt`, `min_line_pt`.

| Code | Severity | Meaning |
|---|---|---|
| `rgb_content_in_print_profile` | warning/info | RGB-like content painted (warning: `kdp-cover`, `coloring-book`; info: `kdp-paperback` interior and generic opt-in) |
| `mixed_rgb_cmyk` | warning/info | RGB-like and CMYK-like content in one file |
| `spot_color_present` | warning/info | Separation/DeviceN spot color painted |
| `icc_profile_present` | warning/info | ICCBased color painted (warning on `kdp-cover`) |
| `icc_output_intent_missing` | info | CMYK/ICC content but no catalog OutputIntent |
| `transparency_present` | warning/info | Alpha/soft-mask/blend/transparency group painted; flatten before print |
| `overprint_present` | info | Applied ExtGState switches overprint on |
| `small_text` | warning | Text below the effective-size threshold (default 7 pt), aggregated |
| `thin_line` | warning | Stroked paths below the effective-width threshold (default 0.75 pt), aggregated |
| `color_check_partial` | warning | Inventory partial (budget/unreadable stream) |

Rule basis, verified 2027-01-01 against KDP's official help.
Create a Paperback Cover
(<https://kdp.amazon.com/en_US/help/topic/G201953020>): cover
images should be in CMYK color; color profiles are not recommended
and are automatically removed before publishing; spot colors are
not compatible with KDP's print-on-demand model (convert to CMYK);
multiple color spaces in one file are not recommended (color
variance); flatten all transparencies; cover text at least 7-point.
Save Your Manuscript File
(<https://kdp.amazon.com/en_US/help/topic/G202145060>): flatten
transparent objects/layers; lines minimum 0.75 point; text at
least 7-point; PDF/X-1a preferred. Paperback Fonts
(<https://kdp.amazon.com/en_US/help/topic/G202145450>): minimum
font size 7 points required. That interior guidance states no
explicit RGB-vs-CMYK rule for manuscript content, so interior RGB
is information, not a KDP violation. KDP names no ICC profile and
publishes no rich-black formula (site search 2027-01-01), so
PrintGuard presents neither as a KDP rule; a missing OutputIntent
is expected for KDP, not a defect. On non-KDP profiles, and for
changed thresholds, the same numbers are heuristics and findings
say so (`rule_basis: "heuristic"`).

Effective font size = Tf size x text-matrix scale x CTM scale x
/UserUnit; invisible and whitespace-only text is excluded.
Effective line width = `w` x CTM scale x /UserUnit for stroked
paths (hairline 0 counts; white-painted strokes excluded;
crop-mark-like lines included in the aggregate). See
[limitations.md](limitations.md) for what is not modelled.

## Arabic / RTL (v0.7.0)

Arabic script detection always runs on extractable text (pypdf
`extract_text` / ToUnicode); `--rtl` / `--no-rtl` (profile key
`rtl`, default on only for `kdp-paperback-rtl`) reverses pagination
expectations: odd pages are left-hand pages with the gutter on the
right, even pages right-hand with the gutter on the left. That
flips the content-geometry gutter side, the bleed outside edge and
the insufficient-bleed inside edge, and every affected message
names the reversed side. Single-sided and blank-page logic are
unaffected (alternation does not depend on direction). Per-file
detail is in the JSON report under `rtl`: Arabic /
presentation-form / Hebrew counts and pages, per-page extraction
status, first/last-page Arabic presence, catalog `/Lang` and
ViewerPreferences direction, fonts on Arabic pages with embedding
verdicts, and the KDP basis below.

| Code | Severity | Meaning |
|---|---|---|
| `arabic_presentation_forms` | warning | Presentation-form chars (U+FB50-FDFF / U+FE70-FEFF) in extractable text; breaks search/copy/re-shaping (heuristic) |
| `arabic_font_not_embedded` | warning | Arabic pages use a font without confirmed embedding, or declare no font (heuristic; glyph coverage not verified) |
| `arabic_kdp_paperback_unsupported` | warning | Arabic text in a KDP paperback profile: Arabic is eBook only on KDP (verified rule, source in finding) |
| `arabic_text_detected` | info | Arabic text in an LTR profile; re-run with `--rtl` if the book is RTL |
| `rtl_metadata_missing` | info | RTL book without `/Lang ar*` and/or ViewerPreferences `Direction R2L` (heuristic; print providers ignore it) |
| `rtl_page_order_info` | info | RTL pagination assumed; first/last-page Arabic presence; reading order cannot be proved |
| `rtl_text_extraction_partial` | warning | Extraction failed/truncated on some pages in RTL mode; counts may be incomplete |

Rule basis, verified 2027-01-01 against KDP's official help.
Book Supported Languages
(<https://kdp.amazon.com/en_US/help/topic/G200673300>): Arabic is
"(eBook only)", eBook-only content cannot be converted into a
paperback, standard color distribution for RTL paperbacks is
limited to Amazon.co.jp. Arabic
(<https://kdp.amazon.com/en_US/help/topic/GUQT4C8J6RR6V8TY>):
"Paperback publishing for the Arabic language isn't currently
available"; Arabic eBooks must be set right-to-left (LTR files are
rejected), should be reflowable text, reviewed in Kindle
Previewer. Save Your Manuscript File
(<https://kdp.amazon.com/en_US/help/topic/G202145060>): RTL
paperback printing only in Hebrew, Yiddish and Japanese (standard
color option not available for those languages); embed all fonts,
fully rather than subsets recommended; submitted files should not
contain metadata. Fix Paperback and Hardcover Formatting Issues
(<https://kdp.amazon.com/en_US/help/topic/G201834260/>): RTL books
have odd numbers on left pages, even on right. No KDP page found
on 2027-01-01 states a Print Previewer limitation specific to RTL
paperbacks, so none is claimed. `kdp-paperback-rtl` therefore
targets Hebrew/Yiddish/Japanese; for Arabic print use another
printer, and for KDP use the Arabic eBook route.

Unicode basis: Arabic block U+0600-06FF, Arabic Supplement
U+0750-077F, Arabic Extended-B U+0870-089F, Arabic Extended-A
U+08A0-08FF count as Arabic; Arabic Presentation Forms-A
U+FB50-FDFF and Forms-B U+FE70-FEFF are compatibility contextual
forms, not needed for coding text (U+FEFF, the byte order mark,
is excluded). See [limitations.md](limitations.md).

## Fix (v0.9.0)

`printguard fix` (or `check --fix`) writes a new copy addressing the
box findings above — `missing_trimbox`, `missing_bleedbox`,
`insufficient_bleed` (only when the page actually has the bleed
area), `trim_size_mismatch` — by setting TrimBox/BleedBox/CropBox
from profile trim + bleed, plus document-info metadata set/strip.
It never overwrites the input, never moves/scales/recolours content,
and cannot create bleed content, embed fonts, or fix DPI/color/
margin findings. The fix report re-checks input and output and
counts box issues before/after; remaining errors keep exit code 1
even though the copy was written. See [usage.md](usage.md#fix-v090)
and [limitations.md](limitations.md).
