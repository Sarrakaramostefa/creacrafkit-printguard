# Changelog

All notable changes to this project will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Safety
- Protect existing reports by default and use atomic no-clobber publication for new reports and fixed copies; recheck source hash and protected paths. Explicit replacements replace directory entries rather than truncating old files. Unsupported hard-link filesystems fail safely.
- Prevent the composite action from logging or uploading stale files after failed checks; only a fresh verified JSON report is eligible for optional artifact upload.

### Security
- Require patched Pillow 13.x for visual/coloring extras, refuse unsupported Pillow versions before rendering, and document the upstream advisories without claiming their exploitability through PrintGuard. Add regression tests and update the license reference.

### Added
- Optional experimental coloring geometry: enclosed/tiny regions, gap sensitivity, local ink thickness, density grid and bounded aligned thumbnail overlap. Synthetic geometry tests; no claim of semantic art quality.

### Added
- Optional local raster preflight: white/blank candidates, dark and colored pixel fractions, exact nonblank raster duplicates and single-sided coloring checks. Render in a subprocess with time, page and pixel limits; incomplete scans cannot return success. PDFium/Pillow remain optional; tests exercise original synthetic PDFs and worker failures.

## [0.11.0] - 2027-01-01

### Added
- Bounded read-only inventory of declared PDF interactive features and document-info PDF/X declarations; explicitly report incomplete scans. No actions executed, links fetched or attachments extracted.
- KDP interior page-count/paper/trim eligibility for paperback and the five official hardcover sizes (US table checked 2027-01-01).

### Fixed
- Apply page-count cap before allocating a secondary page list in the fix path, including output re-check.

- Keep hostile-name report escaping tests portable across Linux, Windows and macOS; exercise raw invalid-byte filenames end-to-end on Linux.
- Avoid creating an unbounded secondary list of PDF pages before applying the inspection cap; pypdf parsing remains cooperative, not sandboxed.
- Clarify legacy runtime and dependency-security limitations.
- Round odd KDP paperback page counts up consistently before spine and cover calculations; validate dimensions, integer page counts, published paper/trim bounds and unavailable combinations. Report both requested and printed counts; unknown trim sizes use global bounds only.
- Reject non-finite CLI DPI, font and line-width thresholds instead of disabling checks silently.
- Separate GitHub Action file paths from CLI options; correct the pypdf advisory reference without weakening the dependency floor.

### Changed
- Build and validate distribution packages in CI, smoke-test a clean wheel installation, and require the release tag to match package metadata before publishing.
- CI adds Windows, macOS and Python 3.13 coverage, read-only repository permissions and job timeouts.

## [0.10.0] - 2027-01-01

### Added
- Composite GitHub Action (`action.yml` at the repository root) so
  book PDFs can be preflight-checked as a CI gate: inputs `files`
  (required, one path per line), `profile`, `trim`, `extra-args`,
  `python-version`, `report-path`, `upload-artifact`,
  `artifact-name`; outputs `exit-code` and `report-path`. Installs
  PrintGuard from the action checkout (`github.action_path`, no PyPI
  needed), writes a JSON report, fails the job on check errors, and
  can upload the report as an artifact even on failure. Inputs reach
  the shell only via environment variables (no script injection via
  input interpolation). Docs in `docs/github-action.md`; copyable
  example workflow in `examples/github-actions/printguard.yml`
  (deliberately not under `.github/workflows/`).
- PyPI readiness (prep only — not published, no account created):
  complete PEP 621/639 metadata in `pyproject.toml` (SPDX
  `license = "MIT"` + `license-files`, readme content type, authors,
  keywords, classifiers, Homepage/Repository/Issues/Changelog/
  Documentation URLs; build now requires `setuptools>=77`),
  `MANIFEST.in` so the sdist carries docs/examples/action/tests,
  and `docs/pypi-publishing.md` with the Trusted Publishing setup,
  the prepared `publish.yml` workflow (kept in docs, not
  `.github/workflows/`), local build/twine/clean-install
  verification, and the blocker list. A PyPI search found no
  existing `creacrafkit-printguard` project; availability is only
  confirmed when the pending publisher is created.

## [0.9.0] - 2027-01-01

### Added
- Safe `fix` (also `check --fix`): writes a NEW copy with
  deterministic TrimBox/BleedBox/CropBox and document-info metadata
  fixes; the input is never overwritten (same path, symlink and
  hard-link aliases refused, even with `--force`; an existing output
  needs `--force`). The copy is written to a temp file, verified
  (re-opened, page count, planned boxes/metadata, structural
  re-check), then renamed into place; on any refusal no output is
  created or modified. Exit 0 = written/planned with a clean
  re-check, 1 = written but re-check errors remain, 2 = refusal.
  - Geometry from profile trim + bleed: interior three-edge
    profiles (KDP paperback/hardcover, IngramSpark) get a
    gutter-flush trim with bleed on outside/top/bottom, reversed
    under `--rtl`; cover profiles get all-side bleed; generic
    profiles a centred trim. The trim+bleed block is centred when
    the page is larger (crop-marks exports). BleedBox is trim
    expanded on the bleed edges, clipped to the MediaBox (boxes
    cannot create bleed content; short bleed warns and stays
    flagged). CropBox is set to the BleedBox so bleed is not
    cropped away (`--keep-cropbox` opts out). MediaBox/ArtBox are
    untouched. A page smaller than the trim is refused;
    `--no-boxes` is the metadata-only escape. For `kdp-cover`
    with `--page-count`, `--trim` is the book trim and the
    wraparound trim box is computed; otherwise cover `--trim` is
    the full cover/spread trim-box size.
  - Metadata: `--title/--author/--subject/--keywords/--producer`
    change only when supplied (empty value removes the entry);
    Creator defaults to a `CreaCrafKit PrintGuard 0.9.0`
    provenance string (`--creator` overrides, empty removes).
    `--strip-metadata` removes all document-info entries and the
    XMP `/Metadata` stream (KDP asks for no metadata); XMP is
    otherwise preserved with a staleness warning.
  - `--dry-run` prints planned per-page changes (text or JSON)
    and writes nothing. Reports include before/after box-issue
    counts from a full re-check of input and output, input/output
    SHA-256, and per-page old/new boxes. Content streams, fonts
    and images are copied by pypdf clone without intentional
    change, but the file structure is rewritten -- proof the
    output before publishing. Encrypted input (password via
    environment variable) produces an unencrypted copy, with a
    warning.

## [0.8.0] - 2027-01-01

### Added
- KDP hardcover and IngramSpark profiles, verified subset only.
  New profiles `kdp-hardcover`, `kdp-hardcover-cover`,
  `ingramspark`, `ingramspark-cover`; new profile key
  `provider_max_pages` (provider page maximum, distinct from the
  `max_pages` inspection cap); `spine --binding
  paperback|hardcover|ingramspark` (non-paperback exits 2 with an
  explanation instead of computing from an invented factor).
  - KDP basis verified 2027-01-01 (Hardcover GAVW3FZZAKA2KY3B;
    Set Trim Size, Bleed, and Margins GVBQ3CMEQW3W2VL6; Create a
    Hardcover Cover GDTKFJPNQCBTMRV6): case laminate, five trim
    sizes, 75-550 pages, same interior bleed/margin/gutter rules;
    cover single PDF, images extend 0.51 in past the front-cover
    edge (wrap), text/images 0.635 in from the book edge, 0.4 in
    hinge, own barcode 2 x 1.2 in at 300 DPI, recommended file
    size <= 40 MB (over 650 MB won't convert), flatten/embed/
    remove crop marks, minimum 300 DPI. The exact five trim sizes,
    a hardcover spine factor and a total cover-size formula were
    not in the official page text retrieved that day, so none is
    encoded: set `--trim`, get exact cover dimensions from KDP's
    cover calculator/template generator (`cover_size_not_verified`
    info), and hardcover spine-text eligibility is reported
    unverified rather than assuming the paperback 79-page rule.
  - IngramSpark basis verified 2027-01-01 (Interior File
    Creation 35306907207821; Cover File Creation 35306346735245;
    Available Trim Sizes 5341425168013; File Problems
    6443532453901): interior separate/single-page, no crop/
    registration/printer marks, fonts embedded, final page blank
    (`ingramspark_final_page_not_blank`), margins recommended
    >= 0.5 in on all sides (geometry basis `ingramspark`), bleed
    0.125 in past trim except the bind side, minimum 18 pages,
    page count divisible by two, color spot colors convert to
    CMYK (RGB warns, basis `ingramspark`), PDF/X-1a:2001
    recommended (not validated); cover full spread, CMYK,
    300 ppi, bleed 0.125 in on all four sides (hardcover wrap
    0.625 in), type safety 0.25 in, barcode mandatory (presence
    not detected), paperback spine text only at 48+ pages
    (`ingramspark_spine_text_not_allowed`). Maximum page count
    depends on paper/binding (840-1200 in the listed options) and
    no spine formula is published, so neither is encoded; exact
    cover dimensions come from IngramSpark's template generator.
    IngramSpark's 240% CMYK guidance is documented, not measured.
    Its profiles disable the KDP 7 pt / 0.75 pt thresholds.

## [0.7.0] - 2027-01-01

### Added
- Arabic / RTL checks. Arabic script detection always runs on
  extractable text (pypdf `extract_text`, per-page failure/
  truncation reported): Arabic block U+0600-06FF plus Supplement/
  Extended-B/Extended-A counts and pages, presentation-form
  (U+FB50-FDFF / U+FE70-FEFF, U+FEFF excluded) warning
  `arabic_presentation_forms`, fonts-on-Arabic-pages embedding
  warning `arabic_font_not_embedded` (glyph coverage not
  verified), catalog `/Lang ar*` and ViewerPreferences
  `Direction R2L` detection (`rtl_metadata_missing`, info/
  heuristic), first/last-page Arabic presence
  (`rtl_page_order_info`; reading order cannot be proved from
  extraction order), and a per-file JSON `rtl` section.
  `--rtl` / `--no-rtl` and profile key `rtl` reverse pagination
  (odd pages left-hand, gutter right; even right-hand, gutter
  left) across content geometry, bleed outside edge and
  insufficient-bleed inside edge, with messages naming the
  reversed side; single-sided/blank logic unaffected. New
  `kdp-paperback-rtl` profile (kdp-paperback rules + `rtl`).
  - KDP basis verified 2027-01-01 (Book Supported Languages
    G200673300; Arabic GUQT4C8J6RR6V8TY; Save Your Manuscript
    File G202145060; Fix Formatting Issues G201834260): Arabic
    is eBook only and "paperback publishing for the Arabic
    language isn't currently available", so `kdp-paperback-rtl`
    targets the RTL paperback languages KDP supports (Hebrew,
    Yiddish, Japanese; standard color option not available for
    them, standard color distribution for RTL paperbacks limited
    to Amazon.co.jp), and Arabic text in a KDP paperback profile
    warns `arabic_kdp_paperback_unsupported`. Arabic eBooks must
    be RTL and reflowable (Kindle Previewer); no RTL-specific
    Print Previewer limitation was found on KDP help that day,
    so none is claimed. Embed all fonts fully (not subsets);
    KDP asks for no metadata, hence metadata findings are info.

## [0.6.0] - 2027-01-01

### Added
- Color check: painted color-space inventory (DeviceGray/RGB/CMYK
  via `g`/`G`, `rg`/`RG`, `k`/`K`, named `cs`/`CS` resources with
  `sc`/`scn`, ICCBased/Separation/DeviceN/Pattern/calibrated
  families, images, shadings), ExtGState transparency (alpha,
  soft mask, blend) and overprint reporting, catalog
  OutputIntent reporting, and aggregated small-text / thin-line
  warnings from effective font size (Tf x text matrix x CTM) and
  effective stroked line width. Per-file JSON `color` section with
  family counts/pages/sources. Findings: `rgb_content_in_print_profile`,
  `mixed_rgb_cmyk`, `spot_color_present`, `icc_profile_present`,
  `icc_output_intent_missing`, `transparency_present`,
  `overprint_present`, `small_text`, `thin_line`,
  `color_check_partial`. Default on for `kdp-paperback`,
  `kdp-cover` and `coloring-book`; `--color-check` /
  `--no-color-check`, `--min-font-pt`, `--min-line-pt` (0
  disables), profile keys `color_check`, `min_font_pt`,
  `min_line_pt` (defaults 7 / 0.75).
  - KDP basis verified 2027-01-01 (Create a Paperback Cover
    G201953020; Save Your Manuscript File G202145060; Paperback
    Fonts G202145450): cover images should be CMYK, spot colors
    convert to CMYK, don't mix color spaces, profiles not
    recommended and removed before publishing, flatten
    transparency, text >= 7 pt, lines >= 0.75 pt. Interior RGB is
    info only (no explicit KDP interior RGB rule); no ICC profile
    name and no rich-black formula are presented as KDP rules,
    because KDP publishes neither. Non-KDP thresholds are
    labelled heuristic.

## [0.5.0] - 2027-01-01

### Added
- Page checks: crop marks, white borders, blank-page runs and an
  opt-in single-sided coloring pattern. Per-page detail in the JSON
  report under `pages[].page_checks`, aggregate under `page_checks`.
  - Crop marks: thin axis-aligned line segments outside the trim at
    page corners (pairs at >= 2 corners) report
    `crop_marks_detected`; a page sized trim + 0.5 in in both
    dimensions (the "crop marks + bleed" export pattern, e.g. Canva
    PDF Print with crop marks and bleed) reports
    `crop_marks_suspected_dimension`, labelled heuristic with the
    measured excess. KDP prohibits crop/trim/printer's marks
    (verified 2027-01-01, KDP help G202145060); strong evidence on
    `kdp-paperback` is an error, otherwise a warning.
  - White border: on bleed profiles, substantial artwork stopping
    short of every bleed edge with a near-uniform frame reports one
    aggregated `white_border_suspected` warning with the gap to each
    bleed edge in mm. Text-only pages and full-bleed art are not
    flagged; an intentional white frame will be (ignore it then).
    KDP bleed rule verified 2027-01-01 (G202145060, GVBQ3CMEQW3W2VL6).
  - Blank pages: no visible painted content inside the trim
    (invisible/whitespace-only/white-painted elements do not count;
    folio-only pages count as blank) reports the blank list, runs and
    longest run. Runs over the verified KDP limits -- 4 consecutive
    at the beginning/middle, 10 at the end (G202145060, G201834260)
    -- report `too_many_consecutive_blank_pages` (error on
    `kdp-paperback`, warning elsewhere), plus a
    `blank_pages_summary` info.
  - Single-sided coloring (`--single-sided`, opt-in,
    `--single-sided-start PAGE` to skip front matter): flags art on
    both sides of a leaf (`single_sided_pattern_break`) and confirms
    the alternating art/blank pattern when it holds. A production
    recommendation against marker bleed-through, not a KDP rule,
    labelled heuristic.
  - Defaults: crop/blank/white-border on for `kdp-paperback` and
    `coloring-book` (white-border only when the profile expects
    bleed); opt in elsewhere with `--crop-marks`, `--blank-pages`,
    `--white-border` (and `--no-...` to disable), or the profile keys
    `crop_mark_check`, `blank_page_check`, `white_border_check`,
    `single_sided`, `single_sided_start_page`.

## [0.4.0] - 2027-01-01

### Added
- Content-geometry check: painted content (text, placed images, filled/
  stroked paths, including nested Form XObjects) is measured against the
  trim box, the safe (top/bottom/outside) margin and the gutter margin,
  with per-page distances in mm in the JSON report
  (`pages[].content_geometry`). Findings: `content_crosses_trim`
  (error when text crosses trim, warning for partial bleed crossings),
  `content_too_close_to_trim`, `content_in_gutter_margin`,
  `content_full_bleed_background` (info; backgrounds reaching the bleed
  edge are exempt), `content_geometry_unreadable` and
  `content_geometry_resource_limit` (warnings, never crashes).
  - On by default for `kdp-paperback` using KDP rules verified
    2027-01-01 against KDP help (bleed 0.125 in on top/bottom/outside;
    outside margins 0.25 in without bleed, 0.375 in with bleed; gutter
    0.375-0.875 in by page count; text must stay within the margins and
    may not bleed, including invisible characters/spaces; odd pages are
    right-hand in left-to-right books). Source URL and check date are
    reported with every KDP geometry finding.
  - Opt-in for other profiles via `--content-geometry`
    (`--no-content-geometry` disables), profile keys
    `content_geometry` / `safe_margin_in` / `gutter_margin_in`. Non-KDP
    defaults are labelled heuristic, not provider rules. `kdp-cover`
    and `coloring-book` stay off by default (cover geometry differs;
    coloring art often bleeds intentionally) — enable explicitly.
  - Text width uses declared font widths when available, else a
    conservative estimate labelled approximate; clipping paths,
    transparency, patterns, shading and inline images are not modelled
    (see docs/limitations.md). Margin findings are therefore warnings;
    only text crossing the trim edge is an error.
  - Trim is taken from the TrimBox, else inferred for bleed-inclusive
    KDP interior pages (gutter edge flush) or generic bleed pages;
    rotation and `/UserUnit` are honoured.

## [0.3.0] - 2027-01-01

### Added
- Optional offline market-research companion (`printguard market`),
  requested 2027-01-01; the PDF checker is unchanged. No scraping and
  no invented Amazon data: niche scores combine only user-supplied
  research numbers with a printed, transparent formula.
  - `market markets`: 17 KDP storefronts (union of the 13 Kindle
    eBook and 14 paperback stores, which differ: BR/MX/IN are
    eBook-only, IE/BE/PL/SE paperback-only) with
    domain/language/currency and format support, verified
    2027-01-01 against KDP help (see docs/market.md).
  - `market calendar --market ES --year 2027`: fixed/movable occasion
    dates per market (Mother's/Father's Day variants, Día de Reyes,
    Día del Libro, back-to-school windows, Halloween, Christmas, ...)
    with computed publish-by dates 60-90 days ahead (`--lead-days`
    for a single lead time). Lunar observances are not computed.
  - `market keywords`: validates the 7 backend slots (length,
    duplicates, title-word waste, subjective/temporary claims in
    EN/ES/FR/DE basics, quotes/HTML).
  - `market niche`: weighted score (demand, competition, reviews
    barrier, price, difficulty, seasonality, series potential) with
    per-factor explanation and warnings, labeled an estimate.
  - `market seeds`: Spanish keyword seed phrases for kids
    coloring/activity niches, labeled examples to verify manually via
    autocomplete, with ES-vs-MX vocabulary notes.
  - `market royalty` (paperback estimate from a user-supplied
    print cost and rate: 50% at/below and 60% at/above the
    per-marketplace price threshold, 40% Expanded
    Distribution, verified 2027-01-01) and `market checklist`
    (pre-publish metadata).

## [0.2.0] - 2027-01-01

### Added
- KDP paperback profile (`kdp-paperback`): interior bleed on three edges
  (top/bottom/outside, 0.125 in), minimum 24 pages, even page count
  warning, gutter margin by page count (0.375-0.875 in) reported with
  source URL and check date (2027-01-01, KDP help
  GVBQ3CMEQW3W2VL6). Rules are documented, not a guarantee of acceptance.
- Trim inference: a bleed-inclusive interior page (e.g. 8.625 x 11.25 in)
  is recognised as trim 8.5 x 11 in and reported as `inferred_trim_in`.
- Spine calculator: `printguard spine --pages N --paper white|cream|
  groundwood|standard-color|premium-color --trim WxH` (text/JSON),
  with KDP paper factors, full wraparound cover size, gutter margin,
  and spine-text eligibility (>= 79 pages, 0.0625 in clearance).
- KDP cover profile (`kdp-cover`) with `--page-count`, `--paper` and
  `--spine-text`: verifies exact full cover size and spine-text rule.

### Security
- Raised the pypdf dependency floor: `pypdf>=7.4.2` on Python 3.10+ and
  `pypdf>=6.21.4` on Python 3.9 (pypdf 7.x dropped 3.9). Older pypdf
  releases carry known memory-exhaustion advisories for crafted PDFs.
  One advisory (GHSA-rvrg-hgq3-7xhv) was still unfixed in 7.4.2 at the
  time, with the fix slated for pypdf 7.5.0; prefer Python 3.10+ and
  keep pypdf updated.

### Fixed
- Critical-review fixes: NaN/Infinity profile values no longer bypass
  limits; bleed margins are capped at the actual page extent; CropBox is
  the trim-size fallback and `/UserUnit` is honoured; zero-size pages are
  errors; same-name fonts with different embedding, null font files,
  mixed CID descendants, and Type3 fonts are judged correctly; invalid
  image dimensions no longer produce fabricated DPI; ICC colour spaces
  report their family name instead of an object repr; the report output
  can no longer overwrite an input or profile file; mixed-case `.Pdf`
  files are found in directory scans; duplicate inputs are checked once;
  non-UTF-8/ANSI-escape file names no longer crash or inject terminal
  escapes; cooperative resource budgets report `resource_limit_reached`
  instead of presenting a partial inventory as complete; the example
  sample PDF is now compressed (~5 KB instead of ~3.2 MB).

## [0.1.0] - 2026-12-30

### Added
- Initial MVP: local PDF preflight CLI (`printguard check`, `printguard profiles`).
- Structure checks: non-PDF, corrupt, empty, and encrypted files.
- Page count, page sizes (pt/in/mm), mixed-size detection, trim-size matching
  with configurable tolerance.
- Media/Crop/Trim/Bleed/Art box reporting, missing/insufficient bleed checks.
- Font listing with embedded-font detection and certainty labels.
- Image listing with pixel dimensions and effective DPI computed from the
  placement matrix when available.
- Built-in profiles: `generic`, `interior-bw`, `coloring-book`, `cover`,
  plus custom JSON profiles.
- Batch checking of files and directories; text, JSON, and HTML reports.
- CI-friendly exit codes: 0 pass, 1 check errors, 2 usage/input error.
