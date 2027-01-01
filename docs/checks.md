# Checks reference

Severities: **error** (fails the check, exit 1), **warning** (fails only with
`--strict-warnings`), **info** (for awareness).

## Structure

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
