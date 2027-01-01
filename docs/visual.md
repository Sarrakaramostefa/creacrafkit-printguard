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
  hashed with SHA-256. Blank pages are excluded. Near duplicates, semantic
  illustration similarity and copied designs are NOT determined.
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
parsing before pixel limits are applied. Use trusted input or OS isolation.

Exit 0 means scan complete (warnings allowed); 1 means strict warnings;
2 means invalid input, unavailable renderer or incomplete scan. JSON includes
status, total pages, measured pages, renderer versions and findings.
No images or PDFs are written; to save JSON, explicitly redirect to a NEW
report filename (never the source PDF). No form initialization, action
execution or URL fetching is requested by the program.

## Licenses

pypdfium2: Apache-2.0 or BSD-3-Clause; bundled PDFium and its dependencies
have separate licenses. See https://pypdfium2.readthedocs.io/en/stable/readme.html#licensing .
Pillow: HPND license, see https://pillow.readthedocs.io/en/stable/about.html .
Keep upstream notices when redistributing binaries. PrintGuard remains MIT.
