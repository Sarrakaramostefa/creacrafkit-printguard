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
- **Color** (v0.6.0) inventories *painted* color spaces (vector/text
  paint operators, placed images, named ColorSpace resources,
  shadings) and reports transparency/overprint/spot/ICC/OutputIntent
  presence, but it is not a colorimetric preflight: no total ink
  coverage, no gamut or rich-black judgement (KDP publishes no
  rich-black formula, so none is presented as a rule), no rendering.
  A color set but never painted counts only as an operator. Clipped-
  away or optional-content-hidden paint is still counted; annotation
  appearances, Type3 glyphs, tiling-pattern streams, soft-mask image
  content and inline images are not inventoried.
  DefaultGray/DefaultRGB/DefaultCMYK remapping is reported as
  present but not applied. Counts are painted elements, not ink area.
  Small-text size is Tf size x text-matrix/CTM scale (horizontal
  scaling and font-specific optical size ignored; invisible and
  whitespace-only text excluded); thin-line width is `w` x the larger
  CTM axis scale (anisotropic scaling and dash patterns approximated;
  white-painted strokes excluded; crop-mark-like lines included).
- **Content geometry** (v0.4.0) measures text/image/path bounding boxes
  against trim, safe margin and gutter, but it is not a renderer:
  - Text width uses declared glyph widths (`/Widths`, CID `/W` + `/DW`)
    when available; otherwise a conservative 0.6 em/character estimate
    is used and `text_width_approximate` is set. Ascent/descent come
    from the FontDescriptor or default to 0.8/-0.2 em. Kerning,
    ligatures, `/Differences` encodings, italic overhang, and
    right-to-left text layout are not modelled, so a text box can
    differ from the rendered ink. Invisible text (rendering mode 3) and
    whitespace-only text are measured, as KDP flags them too.
  - Path boxes use construction points including Bezier control points
    (can overestimate curves); stroked paths expand by half the line
    width, miter joins ignored.
  - Clipping paths, transparency/alpha, patterns, shading (`sh`),
    inline images (`BI`..`EI`), Type3 glyphs, annotations/AcroForm
    appearances, and optional-content visibility are not modelled:
    content hidden only by a clip or transparency is still measured,
    and content painted only through those constructs is missed.
  - Content coordinates are assumed to share the page boxes' coordinate
    system (true for the usual zero-origin MediaBox). The gutter
    side follows the profile's pagination (`rtl` reverses it).
  - Because of this, margin findings are warnings; only text crossing
    the trim edge is an error. Barcode area and image sharpness beyond
    DPI are still not checked.
- **Hardcover / IngramSpark cover size** (v0.8.0) is not verified:
  neither KDP (hardcover) nor IngramSpark publishes a spine factor
  or exact cover-size formula on the official help pages checked
  2027-01-01, so PrintGuard checks only the verified subset
  (single page, bleed/wrap guidance as information, DPI, fonts,
  color, spine-text page minimum where published) and says so
  (`cover_size_not_verified`). Exact dimensions must come from the
  provider's cover calculator/template generator. Likewise the
  exact list of KDP's five hardcover trim sizes was not in the
  retrieved official text and is not encoded; IngramSpark's
  maximum page count (paper/binding-dependent), 240% CMYK ink
  guidance (no ink-coverage summing), barcode presence/placement,
  and PDF/X-1a conformance are not checked.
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
  mismatch plus missing BleedBox. (Since v0.2.0/v0.4.0 the KDP profile
  infers trim from bleed-inclusive interior pages for size and
  content-geometry checks, and gutter/safe margins are measured when
  content geometry is enabled.)
- **Page checks** (v0.5.0) reuse the geometry bounding boxes, so
  they inherit its limits (no clipping/transparency/inline-image
  modelling; white paint is recognised only for DeviceGray/RGB/CMYK
  colour operators). Crop-mark detection needs thin axis-aligned
  segments outside the trim near corners: marks drawn as filled
  shapes, rotated, or inside the trim are missed, and decorative
  corner ticks outside the trim can false-positive. The trim + 0.5 in
  dimension pattern is a heuristic. White-border detection requires
  substantial non-text art and a near-uniform frame, so intentional
  white frames warn and art bleeding on some edges only is left to
  `content_crosses_trim`. Blank means no visible paint inside the
  trim (folio-only counts as blank; a page painted only through
  unmodelled constructs can read as blank). Single-sided assumes
  left-to-right leaves from `--single-sided-start`.
- **Arabic / RTL** (v0.7.0) counts *extractable* text only (pypdf
  `extract_text` / ToUnicode, capped at 1,000,000 chars per page,
  truncation reported): Arabic set as outlines or images, or
  without a usable ToUnicode map, is not counted, and a clean
  result does not prove the rendered Arabic is correct. Extraction
  order is not reading order (extractors commonly reverse RTL
  runs), so page/reading order cannot be proved — only
  first/last-page Arabic presence is reported. Whether an embedded
  font contains Arabic glyphs, and whether shaping (joining,
  ligatures, bidi, tashkeel placement) is correct, is not
  verified; only embedding status of fonts declared on Arabic
  pages is reused. Catalog `/Lang` / ViewerPreferences `R2L` are
  screen/accessibility metadata that print providers ignore (KDP
  asks for no metadata), hence info severity. RTL geometry
  assumes the whole book is RTL from page 1; mixed-direction
  books and cover wraparound mirroring are not modelled.
- **Directory scans** do not follow symlinked subdirectories, and the
  same file passed twice is checked once.
- **Fix** (v0.9.0) changes only page boxes (Trim/Bleed/Crop) and
  document-info metadata on a new copy. It does not move, scale or
  recolour content, embed fonts, raise image DPI, flatten
  transparency, convert colour spaces, or create bleed content —
  a page without bleed area keeps its `insufficient_bleed` finding.
  Trim placement assumes the page extent is the trim+bleed block
  (centred when the page is larger, e.g. crop-marks exports); if
  your export offset the block asymmetrically, the boxes will be
  placed by that rule, not by detecting the artwork — proof the
  output. The file is rewritten by pypdf clone, so structure,
  object numbering and compression change even though content
  streams/fonts/images are copied without intentional change;
  signatures, incremental-update history and encryption are not
  preserved (encrypted input yields an unencrypted copy, warned).
  XMP metadata is preserved as-is or stripped whole, never
  rewritten, so preserved XMP can disagree with updated document
  info. Annotations, AcroForm fields, outlines and optional content
  are carried by the clone but not verified beyond re-opening,
  page count, planned boxes/metadata and a structural re-check.


## Document-feature inventory

Selected catalog, names, form and page annotation dictionaries are walked with
an object budget. No action is executed, URL fetched or attachment extracted.
Uninspected structures, indirect action names, malformed files, unsupported
constructs and encrypted data may hide features. A complete traversal of this
subset is not proof of safety. PDF/X document-info declarations are detected;
XMP-only declarations and actual PDF/X conformance are not verified.


The optional visual scan provides raster heuristics only; it is neither a
colorimetric prepress proof nor an exhaustive quality or malware validator.
See [visual.md](visual.md) for exact thresholds and failure behavior.
