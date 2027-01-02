# Optional visual preflight (experimental)

Install the optional renderer on Python 3.11+:

```shell
python -m pip install "creacrafkit-printguard[visual]"
printguard visual book.pdf --mode coloring --dpi 144 --format json
printguard visual book.pdf --mode coloring --single-sided-start 3 --strict-warnings
```

During development, install `.[visual]` from the source checkout. The base
package does not require the visual dependencies. The worker uses PDFium
through pypdfium2 and Pillow, locally; no uploads, APIs or paid services.

## What is measured

- **Nonwhite fraction:** pixels with minimum RGB channel below 245.
  At most 0.1% nonwhite pixels is a blank candidate, not a guarantee of
  intentional blankness.
- **Dark fraction:** grayscale intensity below 128.
- **Color fraction:** pixels whose maximum and minimum RGB channels differ
  by more than 12. Coloring mode warns above 0.1%; antialiasing and renderer
  color management can affect results.
- Exact nonblank rendered-page duplicates: same dimensions and RGB bytes
  hashed with SHA-256. Blank pages are excluded. Optional aligned thumbnail
  similarity candidates are described below; semantic similarity and copied
  designs are NOT determined.
- Optional single-sided art/blank parity begins at the user-selected page.
  Front matter is excluded from this parity check.

A nonblank coloring page with at most 0.1% dark pixels is flagged for faint
artwork review. Thresholds are initial heuristics, not validated aesthetic
standards. This scan measures visible raster marks, not ink consumption,
CMYK/TAC, original image DPI, closed contours, line widths, Arabic shaping
or PDF/X conformance. Verify all findings against the original page and a
physical proof. The existing structural checks remain separate.

## Failure handling and privacy

DPI 36-300 (default 144); up to 250 pages by default (maximum 2000);
16 million pixels per page and 250 million total by default; 200 MiB input
limit; default 120-second wall-clock timeout (maximum 600). A separate
process isolates renderer crashes and hangs from the CLI. It is **not** a
security sandbox or a hard memory limit; PDFium may allocate memory while
parsing before pixel limits are applied. Raster statistics and SHA-256 are
computed in row-major strips (normally at most 262,144 pixels per strip),
without full-page intermediate channels. The original bitmap and unusually
wide single rows are not bounded by this strip size. This is a memory
optimization, not a hard memory cap. Use trusted input or OS isolation.

Exit 0 means scan complete (warnings allowed); 1 means strict warnings;
2 means invalid input, unavailable renderer or incomplete scan. JSON includes
status, total pages, measured pages, renderer versions and findings.
No images or PDFs are written; to save JSON, explicitly redirect to a NEW
report filename (never the source PDF). No form initialization, action
execution or URL fetching is requested by the program.

## Licenses

pypdfium2: Apache-2.0 or BSD-3-Clause; bundled PDFium and its dependencies
have separate licenses. See https://pypdfium2.readthedocs.io/en/stable/readme.html#licensing .
Pillow 13.0.0: MIT-CMU license expression, see https://pypi.org/project/pillow/13.0.0/ .
Keep upstream notices when redistributing binaries. PrintGuard remains MIT.

## Experimental coloring geometry

Install `.[coloring]` from the source checkout and run `printguard visual book.pdf --mode coloring --line-art --dpi 200 --format json`. Optional NumPy and SciPy (BSD-style licenses) are used locally. Gray below 128 is ink; four-connected white regions not touching the edge are counted. Regions below 4 mm² are flagged; up to 30 example bounding boxes use analysis-pixel coordinates. A one-pixel morphological closing probe estimates gap sensitivity, not artist intent. Local ridge thickness is a raster proxy, not true stroke width; warning threshold 0.15 mm with at least ten samples and 10% below threshold. Density is a 3x3 grid, not an aesthetic score. Aligned 128x128 ink-mask intersection/union above or equal to 0.90 flags a similarity candidate, compared with up to 250 prior art pages. Exact duplicates are handled separately. Analysis is capped at four million pixels and 250,000 white components. Downsampling may miss small features; effective DPI is reported. No semantic or AI quality verdict, and no PDF is modified. Review against original artwork and physical proofs.


## Dependency security floor

The visual/coloring extras require Pillow 13.x (Python 3.11+), starting at
13.0.0, and pypdfium2 5.16.1 or later within major version 5. The worker
refuses unsupported Pillow or pypdfium2 versions, including pre-releases,
before importing the renderer or opening a PDF. See GHSA-v9pv-5gc8-w2m6 and CVE-2026-112403 for
upstream fixes; these do not establish exploitability through PrintGuard.
The base structural parser retains legacy runtime compatibility, with
known limitations documented in SECURITY.md. This is not a sandbox.
