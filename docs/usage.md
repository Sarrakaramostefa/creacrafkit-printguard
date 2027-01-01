# Usage

## Commands

```bash
printguard check [options] FILE_OR_DIR [FILE_OR_DIR ...]
printguard profiles [--format text|json]
printguard spine --pages N [--paper NAME] [--trim WxH] [--binding paperback|hardcover|ingramspark]
printguard --version
```

`check` accepts PDF files and directories. Directories are scanned for
PDF files (extension match is case-insensitive; add `--recursive` for
subfolders — symlinked subdirectories are not followed). The same file
passed twice is checked once. The report output file must not be one of
the input files or the profile file; PrintGuard refuses to overwrite
them. You can also run the tool as `python -m printguard ...`.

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
| `--output FILE` / `-o` | Write report to a file instead of stdout |
| `--strict-warnings` | Exit `1` on warnings, not only errors |
| `--content-geometry` / `--no-content-geometry` | Measure content vs trim/safe/gutter (default on for `kdp-paperback`, `kdp-hardcover`, `ingramspark`) |
| `--crop-marks` / `--no-crop-marks` | Detect crop/trim marks and the trim + 0.5 in export pattern (default on for `kdp-paperback`, `coloring-book`) |
| `--blank-pages` / `--no-blank-pages` | Blank pages and consecutive runs, KDP limits 4/10 (default on as above) |
| `--white-border` / `--no-white-border` | Uniform white frame short of the bleed edges (bleed profiles; default on as above) |
| `--single-sided` / `--no-single-sided` | Alternating art/blank coloring pattern, heuristic (opt-in) |
| `--single-sided-start PAGE` | First art page of the single-sided pattern (skip front matter) |
| `--color-check` / `--no-color-check` | Color-space inventory, transparency/overprint, small-text/thin-line warnings (default on for `kdp-paperback`, `kdp-cover`, `kdp-hardcover(-cover)`, `ingramspark(-cover)`, `coloring-book`) |
| `--page-count N` | Interior page count for cover checks (KDP paperback spine, IngramSpark spine text) |
| `--spine-text` | Cover has spine text (KDP paperback ≥79 pp; IngramSpark paperback ≥48 pp; KDP hardcover unverified) |
| `--paper NAME` | KDP paperback paper factor: white, cream, groundwood, standard-color, premium-color |
| `--min-font-pt PT` | Small-text threshold (default 7; `0` disables; setting it enables the color check) |
| `--min-line-pt PT` | Thin-line threshold (default 0.75; `0` disables; setting it enables the color check) |
| `--rtl` / `--no-rtl` | RTL pagination: odd pages left-hand, gutter right (default on for `kdp-paperback-rtl`; Arabic detection always runs) |
| `--password-env VAR` | Env var holding a PDF password (default `PRINTGUARD_PDF_PASSWORD`) |

## Exit codes

| Code | Meaning |
|---|---|
| `0` | Checks passed (warnings allowed unless `--strict-warnings`) |
| `1` | One or more check errors |
| `2` | Usage/input error: bad arguments, missing input, invalid profile, unwritable report file |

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
