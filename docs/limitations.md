# Limitations — what PrintGuard cannot honestly determine

PrintGuard prefers an explicit "unknown" over a confident guess.

- **Font embedding** is `confirmed` only when a `FontDescriptor` with (or
  without) an embedded font-file stream is inspected, including descendant
  fonts of Type0/CID fonts. Fonts without an inspectable descriptor report
  `embedded: null` and a `font_embedding_unknown` warning. Standard-14 fonts
  without a descriptor are reported as not embedded with `heuristic`
  certainty (they are resident in readers by spec).
- **Effective image DPI** is computed only for images placed by a `Do`
  operator under a transformation matrix we model (page content and nested
  Form XObjects, `q`/`Q`/`cm`). Images that are embedded but never placed,
  placed via patterns/Type3 glyphs, or masked/cropped in complex ways report
  `effective_dpi: null`. Inline images (`BI`…`EI`) are not yet inventoried.
- **Color** is reported per image (`color_space`) but not yet judged:
  PrintGuard does not currently fail RGB content for print, check ICC
  profiles, total ink coverage, or overprint/transparency flattening.
- **Content quality** (text near trim edge / safe margins, barcode area,
  spine text rules, image sharpness beyond DPI) is not checked in this MVP.
- **Provider acceptance** is never guaranteed. Providers change specs and
  run their own validators; treat PrintGuard as an early-warning tool.
- **Parsing** relies on pypdf with `strict=False`; a file pypdf can open may
  still be rejected by stricter parsers, and vice versa. Active content
  (JavaScript/actions) is never executed.
- **Resource limits** are cooperative (file size, page count, recursion
  depth, and budgets for content operations, form visits, and font/image
  inventory size — exhaustion is reported as `resource_limit_reached`),
  not a hard sandbox. Parsing itself (pypdf) can still use substantial
  memory on a crafted file. For bulk checks of untrusted files, run in a
  container.
- **Inventory scope:** fonts and images are inventoried from page
  resources and nested Form XObjects. Fonts/images used only in
  annotations, AcroForm appearances, patterns, or Type3 glyphs are not
  inventoried, and a font declared in resources but never used on the
  page is still reported. Inline images are not inventoried (above).
- **Bleed model:** profiles expect bleed on all four sides, expressed
  with TrimBox/BleedBox. A provider-style file whose page size already
  includes bleed (e.g. an 8.625 x 11.25 in page for an 8.5 x 11 in trim)
  but which carries no TrimBox/BleedBox will be reported as a trim-size
  mismatch plus missing BleedBox; PrintGuard does not infer trim from
  page size. Minimum page counts, gutter/safe margins, blank-page and
  single-sided patterns, and spine width are not checked in this MVP.
- **Directory scans** do not follow symlinked subdirectories, and the
  same file passed twice is checked once.
