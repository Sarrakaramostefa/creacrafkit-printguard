# Usage

## Commands

```bash
printguard check [options] FILE_OR_DIR [FILE_OR_DIR ...]
printguard fix INPUT.pdf -o OUTPUT.pdf [options]   # or: check --fix INPUT.pdf -o OUTPUT.pdf
printguard profiles [--format text|json]
printguard spine --pages N [--paper NAME] [--trim WxH] [--binding paperback|hardcover|ingramspark]
printguard --version
```

`spine` and `kdp-cover` round odd manuscript page counts up to an even printed count. Published paperback paper/trim limits are checked for known kdp.amazon.com trim sizes; other sizes receive only global paper bounds. The JSON spine report includes requested and printed counts and whether trim-specific limits are verified. Confirm all configurations with KDP's official calculator.

`check` accepts PDF files and directories. Directories are scanned for
PDF files (extension match is case-insensitive; add `--recursive` for
subfolders — symlinked subdirectories are not followed). The same file
passed twice is checked once. The report output file must not be one of
the input files or the profile file; PrintGuard refuses to overwrite
them. Existing report paths are refused by default; use `--overwrite-report`
only when you intend to replace a report. New outputs use atomic hard-link
publication and fail safely on filesystems without hard-link support.
Explicit replacements replace the directory entry rather than truncating
the old file. Use a trusted output directory. You can also run the tool as `python -m printguard ...`.

## Options

| Option | Meaning |
|---|---|
| `--profile NAME_OR_JSON` | Built-in profile or custom JSON profile file (default `generic`) |
| `--trim WxH` | Target trim size, e.g. `8.5x11` or `216x279mm` |
| `--tolerance-in N` | Allowed trim deviation in inches (profile value; built-ins use `0.02`) |
| `--bleed-in N` | Required bleed beyond trim, in inches |
| `--min-dpi N` | Minimum effective image DPI (`0` disables) |
| `--max-file-size-mb N` | Refuse to parse larger files (profile value; built-ins use `200`) |
| `--max-pages N` | Maximum pages inspected per file (profile value; built-ins use `2000`) |
| `--recursive` | Scan directories recursively |
| `--format text\|json\|html` | Report format (default `text`) |
| `--output FILE` / `-o` | Write a new report file instead of stdout |
| `--overwrite-report` | Explicitly replace an existing report (not inputs/profile; check only) |
| `--strict-warnings` | Exit `1` on warnings, not only errors |
| `--content-geometry` / `--no-content-geometry` | Measure content vs trim/safe/gutter (default on for `kdp-paperback`, `kdp-hardcover`, `ingramspark`) |
| `--crop-marks` / `--no-crop-marks` | Detect crop/trim marks and the trim + 0.5 in export pattern (default on for `kdp-paperback`, `coloring-book`) |
| `--blank-pages` / `--no-blank-pages` | Blank pages and consecutive runs, KDP limits 4/10 (default on as above) |
| `--white-border` / `--no-white-border` | Uniform white frame short of the bleed edges (bleed profiles; default on as above) |
| `--single-sided` / `--no-single-sided` | Alternating art/blank coloring pattern, heuristic (opt-in) |
| `--single-sided-start PAGE` | First art page of the single-sided pattern (skip front matter) |
| `--color-check` / `--no-color-check` | Color-space inventory, transparency/overprint, small-text/thin-line warnings (default on for `kdp-paperback`, `kdp-cover`, `kdp-hardcover(-cover)`, `ingramspark(-cover)`, `coloring-book`) |
| `--page-count N` | Interior page count for cover checks (KDP paperback spine, IngramSpark spine text) |
| `--spine-text` | Cover has spine text (KDP paperback ≥80 printed pp after rounding; IngramSpark paperback ≥48 pp; KDP hardcover unverified) |
| `--paper NAME` | KDP paperback paper factor: white, cream, groundwood, standard-color, premium-color |
| `--min-font-pt PT` | Small-text threshold (default 7; `0` disables; setting it enables the color check) |
| `--min-line-pt PT` | Thin-line threshold (default 0.75; `0` disables; setting it enables the color check) |
| `--rtl` / `--no-rtl` | RTL pagination: odd pages left-hand, gutter right (default on for `kdp-paperback-rtl`; Arabic detection always runs) |
| `--password-env VAR` | Env var holding a PDF password (default `PRINTGUARD_PDF_PASSWORD`) |
| `--fix` | With `check`: fix one input file to a new copy (see below); `-o` is then the fixed PDF, not the report |

## Fix (v0.9.0)

`printguard fix INPUT.pdf -o OUTPUT.pdf` (equivalently
`printguard check --fix INPUT.pdf -o OUTPUT.pdf`, one file only)
writes a **new copy** with deterministic page-box and metadata fixes.
Safety rules, in order:

- The input is never opened for writing. An output resolving to the
  input (same path, symlink or hard-link alias) is refused, even
  with `--force`. The profile JSON file is likewise protected.
- An existing output is refused unless `--force`.
- The copy is written to a temp file in the output directory,
  verified (re-opened, same page count, planned boxes/metadata
  present, structural re-check), and only then renamed into place.
  On any refusal (exit `2`) no output is created or modified.
- Only `/TrimBox`, `/BleedBox`, `/CropBox` and document-info
  metadata change. Content streams, fonts and images are copied by
  pypdf clone without intentional change, but the file structure,
  object numbering and compression are rewritten — proof the output
  and use the provider's previewer before publishing.
- Encrypted input (password via `--password-env`) produces an
  **unencrypted** copy, with a warning in the report.

Box geometry is derived from profile trim + bleed (`--trim`,
`--bleed-in` override the profile):

| Profile kind | Trim placement | Bleed edges |
|---|---|---|
| Interior three-edge (`kdp-paperback(-rtl)`, `kdp-hardcover`, `ingramspark`) | Flush with the gutter edge of the trim+bleed block; odd pages right-hand (gutter left), even left-hand; `--rtl` reverses | Outside, top, bottom |
| Cover (`cover`, `kdp-cover`, `kdp-hardcover-cover`, `ingramspark-cover`) | Centred | All four |
| Generic (`generic` + `--trim`, `coloring-book`, `interior-bw`, custom) | Centred | All four |

Details and decisions:

- If the page is larger than trim+bleed (e.g. a crop-marks export),
  the trim+bleed block is centred in the page extent and the extra
  area falls outside the BleedBox/CropBox; the report warns.
- `BleedBox` = trim expanded by the bleed on the bleed edges,
  **clipped to the MediaBox**. Boxes cannot create bleed content:
  a trim-size page gets correct boxes but keeps its
  `insufficient_bleed` finding, with a warning.
- `CropBox` is **set to the BleedBox** (v0.9.0 decision) so a stale
  CropBox cannot crop the bleed area away; `--keep-cropbox` leaves
  it untouched (and warns if it clips the bleed). MediaBox and
  ArtBox are never changed.
- A page smaller than the target trim is refused (no guessing);
  `--no-boxes` performs a metadata-only fix instead. Profiles
  without a trim size need `--trim` for the box fix.
- Cover `--trim` is the **full cover/spread trim-box size**
  (including spine), except `kdp-cover` with `--page-count`
  (and `--paper`), where `--trim` is the book trim and the
  wraparound trim box is computed from the verified KDP factors.
  Hardcover/IngramSpark cover size is not computed (no published
  formula) — take the spread size from the provider template.
- Rotated pages (90/270°) and `/UserUnit` are handled in unrotated
  page coordinates; the gutter edge rotates with the page.

Metadata options: `--title`, `--author`, `--subject`, `--keywords`,
`--producer` change only when supplied, and an empty value
(`--title ""`) removes that entry. `--creator` defaults to a
`CreaCrafKit PrintGuard <version>` provenance string. Other entries
(dates etc.) are preserved. `--strip-metadata` removes **all**
document-info entries and the XMP `/Metadata` stream — KDP asks for
no metadata in submitted files — and cannot be combined with the
setters. Without stripping, XMP is preserved unchanged and the
report warns it may contain older title/creator values.

`--dry-run` prints the planned per-page changes and writes nothing
(`-o` optional). `--format json` emits the full fix report: input/
output names, sizes and SHA-256, profile/mode/trim/bleed/rtl,
per-page old/new boxes with changes and warnings, metadata
before/after, and before/after re-check summaries with box-issue
counts (`missing_trimbox`, `missing_bleedbox`, `insufficient_bleed`,
`trim_size_mismatch`, …). Text format lists up to 50 pages.

Examples:

```bash
printguard fix book.pdf -o book-fixed.pdf --profile kdp-paperback --trim 8.5x11
printguard fix book.pdf -o book-fixed.pdf --profile kdp-paperback --trim 8.5x11 --rtl --strip-metadata
printguard fix cover.pdf -o cover-fixed.pdf --profile kdp-cover --trim 8.5x11 --page-count 100 --paper white
printguard fix book.pdf --dry-run --profile coloring-book --format json
printguard check --fix book.pdf -o book-fixed.pdf --profile kdp-paperback --trim 8.5x11 --title "My Book" --author "An Author"
```

## Exit codes

| Code | Meaning |
|---|---|
| `0` | Checks passed (warnings allowed unless `--strict-warnings`); for `fix`, copy written (or planned with `--dry-run`) and its re-check has no errors |
| `1` | One or more check errors; for `fix`, the copy **was written** but its re-check still has errors (see the report) |
| `2` | Usage/input error: bad arguments, missing input, invalid profile, unwritable report file; for `fix`, a refusal — no output created or modified |

If some inputs are missing but others were checked, the report is still
produced and the exit code is `2`.

## CI recipe (GitHub Actions)

```yaml
- uses: actions/setup-python@v5
  with: { python-version: "3.12" }
- run: pip install creacrafkit-printguard
- run: printguard check --profile interior-bw --strict-warnings books/interior.pdf
```

## JSON reports

`--format json` emits a versioned document (`schema_version: 1`) with the
profile used, per-file status, pages, fonts, images, and issues
(`code`, `severity`, `message`, `page`, `details`). When content
geometry is enabled, each page also carries `content_geometry` with
bounding boxes and distances to trim in mm. Page checks add
`pages[].page_checks` and a per-file `page_checks` aggregate
(blank list/runs, crop-mark and white-border pages, single-sided
pattern) when enabled. The color check adds a per-file `color`
section (painted families with counts/pages/sources, transparency,
overprint, OutputIntents, small-text/thin-line aggregates with rule
basis and source). The per-file `rtl` section carries Arabic /
presentation-form counts and pages, catalog `/Lang` and
ViewerPreferences direction, fonts on Arabic pages, and the KDP
Arabic basis (eBook only, verified 2027-01-01). Issue codes are stable
API; see [checks.md](checks.md).


## Optional visual preflight

See [visual.md](visual.md) for installation, command examples, JSON findings,
limits and exit codes. Run alongside the structural `check`, not instead of it.
