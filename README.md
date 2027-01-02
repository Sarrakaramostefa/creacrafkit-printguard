# CreaCrafKit PrintGuard

[العربية](README.ar.md) · [Français — guide rapide](docs/quickstart.fr.md) · English

[![PyPI](https://img.shields.io/pypi/v/creacrafkit-printguard)](https://pypi.org/project/creacrafkit-printguard/)
[![Python](https://img.shields.io/pypi/pyversions/creacrafkit-printguard)](https://pypi.org/project/creacrafkit-printguard/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Local PDF preflight checks for print publishing** — catch trim-size, bleed,
font-embedding, and image-resolution problems *before* you upload a book to a
print provider.

PrintGuard runs entirely on your machine. Your files are never uploaded
anywhere, and no account or API key is needed.

The document-feature inventory flags declared scripts, external actions,
attachments, interactive forms/media, and PDF/X document-info declarations.
It never executes actions or extracts attachments; this is not a malware scan
or a PDF/X conformance certification.

> ⚠️ PrintGuard is a generic preflight helper. It is not affiliated with
> Amazon KDP or any other print provider, and a passing report does **not**
> guarantee that a provider will accept your file. Always check your
> provider's current specifications.

## What it checks

- **File structure** — non-PDF files, corrupt/truncated PDFs, empty files,
  password-encrypted PDFs.
- **Pages** — page count; every page's size in points, inches, and mm;
  mixed page sizes; match against a target trim size within a configurable
  tolerance.
- **Page boxes** — Media/Crop/Trim/Bleed/Art boxes; missing `BleedBox` and
  insufficient bleed margin beyond the trim box.
- **Fonts** — fonts declared in page resources, whether each is embedded,
  and how certain that verdict is (`confirmed` vs `heuristic` vs unknown —
  never guessed). Fonts used only inside annotations or form fields are
  not inventoried yet (see [limitations](docs/limitations.md)).
- **Images** — pixel dimensions and *effective* DPI computed from the actual
  placement matrix in the content stream; when placement cannot be modelled,
  DPI is reported as `null`, not fabricated.
- **Content geometry** — text, image, and path bounding boxes measured
  against the trim edge, safe margin, and gutter, with per-page distances
  in mm (on by default for `kdp-paperback`; `--content-geometry` elsewhere).
  Full-bleed backgrounds are recognised; text crossing trim is an error,
  margin findings are warnings because text measurement is approximate.
- **Page checks** — probable crop/trim marks at page corners (and the
  trim + 0.5 in "crop marks + bleed" export size), a uniform white
  frame short of the bleed edges, blank pages and consecutive blank
  runs (KDP limits: 4 at beginning/middle, 10 at end, verified
  2027-01-01), and an opt-in single-sided coloring pattern
  (`--single-sided`: art alternating with blank verso; a
  recommendation, not a KDP rule). On by default for
  `kdp-paperback` and `coloring-book`.
- **Color check** — painted color-space inventory (DeviceGray/RGB/CMYK,
  ICCBased, Separation/DeviceN spot, Pattern, calibrated) for vector/text
  paint operators and images, with per-family counts and pages in the JSON
  `color` section; RGB-in-print, mixed RGB+CMYK, spot-color, ICC-profile,
  transparency/overprint and OutputIntent findings; small-text (< 7 pt
  effective) and thin-line (< 0.75 pt effective) aggregates. On by default
  for `kdp-paperback`, `kdp-cover` and `coloring-book`
  (`--color-check` / `--no-color-check`, `--min-font-pt`, `--min-line-pt`).
  KDP basis verified 2027-01-01: cover images should be CMYK, no spot
  colors, don't mix color spaces, profiles are removed, flatten
  transparency, text >= 7 pt, lines >= 0.75 pt. Interior RGB is info only
  (KDP states no explicit interior RGB rule); no rich-black formula is
  presented as a KDP rule, because KDP publishes none.
- **Arabic / RTL** — extractable-text Arabic detection (Arabic
  block U+0600–06FF plus Supplement/Extended; presentation forms
  U+FB50–FDFF / U+FE70–FEFF flagged because they break search and
  re-shaping), fonts-on-Arabic-pages embedding, catalog `/Lang` and
  ViewerPreferences `Direction R2L` detection, and `--rtl`
  pagination (odd pages left-hand, gutter on the right) reversing
  content-geometry gutter and bleed sides. JSON `rtl` section.
  KDP basis verified 2027-01-01: **Arabic is eBook only on KDP —
  paperback publishing for Arabic isn't currently available**;
  RTL paperback printing is supported only in Hebrew, Yiddish and
  Japanese, which is what `kdp-paperback-rtl` is for. Arabic text
  checked against a KDP paperback profile warns
  (`arabic_kdp_paperback_unsupported`).
- **Batch mode** — check many files or a whole folder at once.
- **Reports** — human-readable text, machine-readable JSON, standalone HTML.
- **CI-friendly exit codes** — `0` pass, `1` check errors, `2` usage/input error.

## Install

Requires Python 3.9+. The only runtime dependency is
[pypdf](https://pypi.org/project/pypdf/) (pure Python, BSD-3-Clause).

```bash
pip install creacrafkit-printguard
```

Or from source:

```bash
git clone https://github.com/Sarrakaramostefa/creacrafkit-printguard.git
cd creacrafkit-printguard
pip install .
```

## Quick start

```bash
# Generate an original sample PDF and check it
python examples/make_sample_pdf.py sample.pdf
printguard check --profile coloring-book sample.pdf

# Check your own files
printguard check --profile interior-bw my-book-interior.pdf
printguard check --profile cover --trim 17.5x11.25 my-cover.pdf

# Batch-check a folder, JSON report for CI
printguard check --profile interior-bw --recursive --format json ./books/

# HTML report you can share with a collaborator
printguard check --profile coloring-book --format html -o report.html book.pdf
```

Example output:

```text
CreaCrafKit PrintGuard 0.11.0 — profile: coloring-book
Overall: WARN (1 file(s), 0 error(s), 1 warning(s), 0 info)

[WARN] sample.pdf
  pages: 3 | page size(s): 8.5 x 11 in | fonts: 0 | images: 3
  color: device_rgb x3 | small text: 0 | thin lines: 0 | transparency: 0
  WARNING [rgb_content_in_print_profile] RGB content painted on page(s) 1, 2, 3 in a print profile; print is CMYK/grayscale, so RGB colors may shift. Convert to CMYK (color) or grayscale/black (black-ink interior). Heuristic print guidance, not a provider rule.

Note: generic preflight only; this does not guarantee acceptance by any print provider.
```

## Fixing boxes and metadata (v0.9.0)

`printguard fix` writes a **new copy** with deterministic
TrimBox/BleedBox/CropBox and document-info metadata fixes. The input
file is never overwritten — the same path (including symlink/hard-link
aliases) is refused even with `--force`, and an existing output needs
`--force`.

```bash
# KDP interior exported at bleed size but missing TrimBox/BleedBox
printguard fix book.pdf -o book-fixed.pdf --profile kdp-paperback --trim 8.5x11

# Same, right-to-left pagination, metadata stripped for upload
printguard fix book.pdf -o book-fixed.pdf --profile kdp-paperback-rtl --trim 8.5x11 --strip-metadata

# Preview every planned change without writing a file
printguard fix book.pdf --dry-run --profile kdp-paperback --trim 8.5x11 --format json

# Equivalent wrapper form
printguard check --fix book.pdf -o book-fixed.pdf --profile kdp-paperback --trim 8.5x11
```

Geometry follows the profile: interior three-edge profiles (KDP,
IngramSpark) get a gutter-flush trim with bleed on outside/top/bottom
(reversed with `--rtl`); covers get all-side bleed; generic profiles a
centred trim. BleedBox is clipped to the MediaBox — boxes cannot
create bleed content that is not on the page, so short bleed still
warns after the fix. CropBox is set to the BleedBox unless
`--keep-cropbox`. `--title/--author/--subject/--keywords/--producer`
change only when supplied (empty removes), Creator defaults to a
PrintGuard provenance string, and `--strip-metadata` removes document
info plus XMP (KDP asks for no metadata). Content streams, fonts and
images are copied without intentional change, but pypdf rewrites the
file structure — proof the fixed copy before publishing. Encrypted
input produces an unencrypted copy, with a warning. The report shows
per-page old/new boxes and before/after box-issue counts from a full
re-check; exit `1` means the copy was written but re-check errors
remain, `2` means refusal and no output. See
[usage](docs/usage.md#fix-v090).

## Profiles

| Profile | Trim | Bleed | Min image DPI | Notes |
|---|---|---|---|---|
| `generic` | — | — | 150 | No fixed size; structure, fonts, mixed sizes |
| `interior-bw` | 6 × 9 in | 0 | 300 | Common B&W book interior |
| `coloring-book` | 8.5 × 11 in | 0.125 in | 300 | Activity/coloring interior |
| `cover` | set with `--trim` | 0.125 in (required) | 300 | Cover width depends on spine; no fixed trim |
| `kdp-paperback` | set with `--trim` | 0.125 in (3 edges) | 300 | KDP interior: min 24 pp, even count, gutter by page count, content geometry on |
| `kdp-paperback-rtl` | set with `--trim` | 0.125 in (3 edges) | 300 | As `kdp-paperback`, RTL pagination (gutter reversed). KDP RTL paperback: Hebrew/Yiddish/Japanese only — **not** Arabic (eBook only) |
| `kdp-cover` | `--trim` + `--page-count` | 0.125 in | 300 | KDP wraparound cover + spine verification |
| `kdp-hardcover` | set with `--trim` | 0.125 in (3 edges) | 300 | KDP hardcover interior: 75–550 pp, even count, gutter by page count, geometry on |
| `kdp-hardcover-cover` | — | wrap (see notes) | 300 | Verified subset only: single page, fonts/DPI/color; exact size/spine NOT verified (no published formula) |
| `ingramspark` | set with `--trim` | 0.125 in (3 edges) | 300 | IngramSpark color interior: min 18 pp, even count, 0.5 in recommended margins, final page blank, CMYK expectation |
| `ingramspark-cover` | — | 0.125 in (4 sides) | 300 | Paperback cover spread subset: single page, CMYK, spine text ≥48 pp; exact size/spine NOT verified (template generator) |

Generic presets use common sizes. The `kdp-*` and `ingramspark*`
profiles encode provider rules verified 2027-01-01 against official
help pages (source and date are reported in findings). Neither KDP
(hardcover) nor IngramSpark publishes a spine factor / exact cover
formula on those pages, so cover size for `kdp-hardcover-cover` and
`ingramspark-cover` is explicitly not verified — use the provider's
template generator. Providers change specifications; no profile
guarantees acceptance.

```bash
printguard check book.pdf --profile kdp-paperback --trim 8.5x11
printguard check cover.pdf --profile kdp-cover --trim 8.5x11 --page-count 100 --paper white --spine-text
printguard spine --pages 300 --paper cream --trim 6x9
printguard check book.pdf --profile kdp-hardcover --trim 6x9
printguard check book.pdf --profile ingramspark --trim 6x9
printguard check cover.pdf --profile ingramspark-cover --page-count 100 --spine-text
``` Use a custom JSON profile for your exact requirements
(see [`examples/custom-profile.json`](examples/custom-profile.json) and
[`docs/profiles.md`](docs/profiles.md)):

```bash
printguard check --profile examples/custom-profile.json book.pdf
printguard profiles   # list built-in profiles
```

Useful overrides: `--trim 8.5x11` (or `216x279mm`), `--tolerance-in`,
`--bleed-in`, `--min-dpi`, `--max-file-size-mb`, `--max-pages`,
`--strict-warnings`, `--content-geometry` / `--no-content-geometry`
(content vs trim/safe/gutter; heuristic margins outside the KDP
profile, labelled as such), `--crop-marks`, `--blank-pages`,
`--white-border`, `--single-sided`, `--color-check` (each with a
`--no-...` form), `--min-font-pt` / `--min-line-pt` (0 disables),
`--rtl` / `--no-rtl` (RTL pagination; Arabic detection always runs).

Encrypted PDF? Pass the password through an environment variable (never as a
CLI argument): `PRINTGUARD_PDF_PASSWORD=... printguard check book.pdf`.

## Market-research companion (optional, offline)

`printguard market` helps plan what to publish and when, without
touching the PDF checker and without any scraping or invented Amazon
data — scores use only numbers you researched yourself:

```bash
printguard market markets                                   # 17 KDP storefronts (eBook/paperback sets differ)
printguard market calendar --market ES --year 2027          # occasions + publish-by
printguard market keywords --lang es --title "..." "phrase" # 7-slot validation
printguard market niche --demand 8 --competition 800 --avg-price 9.99 --avg-reviews 25
printguard market seeds --category coloring-kids            # Spanish seeds to verify
printguard market royalty --price 9.99 --print-cost 3.20
printguard market checklist
```

See [docs/market.md](docs/market.md).

## GitHub Action (CI gate)

PrintGuard can run in GitHub Actions straight from this repository —
no PyPI install needed. Copy
[`examples/github-actions/printguard.yml`](examples/github-actions/printguard.yml)
to `.github/workflows/printguard.yml` in your book repository:

```yaml
      - uses: actions/checkout@v4
      - uses: Sarrakaramostefa/creacrafkit-printguard@v0.10.0
        with:
          files: |
            books/interior.pdf
            books/cover.pdf
          profile: kdp-paperback
          trim: 8.5x11
          upload-artifact: "true"
```

The step fails the job on check errors (exit 1) and can upload the
JSON report as an artifact. Inputs, outputs and security notes:
[docs/github-action.md](docs/github-action.md).

## Documentation

- [Usage](docs/usage.md) — commands, options, exit codes, CI recipes
- [GitHub Action](docs/github-action.md) — run PrintGuard as a CI gate
- [PyPI publishing](docs/pypi-publishing.md) — maintainer release checklist (Trusted Publishing)
- [Market companion](docs/market.md) — calendar, keywords, niche scoring
- [Checks reference](docs/checks.md) — every issue code and severity
- [Profiles](docs/profiles.md) — built-ins and custom JSON schema
- [Limitations](docs/limitations.md) — what PrintGuard cannot honestly determine

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q          # or: python -m unittest discover -s tests
```

Test PDFs are generated programmatically — the repository contains no binary
fixtures and no third-party book files. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE) © CreaCrafKit. The sole runtime dependency, pypdf, is
BSD-3-Clause licensed.


### Experimental visual preflight (optional)

Install `.[visual]` from source and run `printguard visual book.pdf --mode coloring`.
Detect blank candidates, exact nonblank raster duplicates, colored pixels and
single-sided parity issues. See [visual guide](docs/visual.md) for thresholds,
limits, licenses and important accuracy/security caveats.
