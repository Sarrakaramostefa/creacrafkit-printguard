# Roadmap

PrintGuard is an early MVP. Direction, in rough priority order:

## Near term
- ~~Crop-mark / white-border detection, consecutive blank pages,
  single-sided coloring pattern~~ shipped in v0.5.0. Follow-ups:
  filled-shape crop marks, cover white-border geometry.
- ~~Content-geometry check (content vs trim/safe/gutter)~~ shipped in
  v0.4.0. Follow-ups: clipping-path and inline-image modelling, cover
  safe-area geometry for `kdp-cover`,
  ~~right-to-left pagination option~~ shipped in v0.7.0.
- ~~Color-space checks (RGB vs CMYK) for images and vector content,
  transparency / overprint warnings, small-text / thin-line
  warnings~~ shipped in v0.6.0. Follow-ups: total ink coverage,
  inline-image and pattern-stream inventory.
- ~~Arabic/RTL checks~~ shipped in v0.7.0 (Arabic detection,
  presentation forms, RTL gutter/bleed reversal,
  `kdp-paperback-rtl` for Hebrew/Yiddish/Japanese; Arabic is
  eBook only on KDP). Follow-ups: mixed-direction books, RTL
  cover wraparound mirroring.
- ~~KDP hardcover + IngramSpark profiles~~ shipped in v0.8.0
  (verified subset; exact cover size/spine not computed because no
  spine formula is published on official help pages). Follow-ups:
  spine factors if providers publish them (hardcover trim list checked in v0.11.0),
  barcode-area detection, total ink coverage for IngramSpark's
  240% CMYK guidance.
- GitHub Action and PyPI Trusted Publishing: v0.10.0 published; v0.11.0
  adds cross-platform CI, package validation and a release-tag guard.
  See `docs/pypi-publishing.md` for the current release procedure.
- v0.11.0: bounded document-feature inventory, PDF/X declaration hints
  and improved KDP eligibility checks (not malware detection or PDF/X validation).
- Next: optional local visual preflight with a separately licensed renderer,
  deterministic coloring-art QA and Arabic/multilingual diagnostics. Validate
  accuracy on original fixtures before advertising new capabilities.
- PDF/X and PDF/A identification (reporting only, no conversion).
- ~~Spine-width helper~~ shipped in v0.2.0 with KDP profiles.

## Medium term
- ~~Optional `--fix` for safe, lossless metadata/box fixes (never rewriting
  page content silently)~~ shipped in v0.9.0 as `printguard fix`
  (also `check --fix`): new copy only, gutter-flush/centred/cover
  box geometry, metadata set/strip, dry-run, re-check verification.
  Follow-ups: incremental-update writing to preserve file structure,
  XMP rewriting instead of preserve-or-strip.
- Watch mode for a folder during book production.
- Machine-readable rule catalogue so other tools can consume check codes.
- Market companion follow-ups (offline only): more seed languages
  (FR/DE/IT/PT), category/BISAC helper, per-market price-band notes
  from user-entered comparables. Shipped so far (Unreleased):
  occasion calendar with publish-by dates, keyword validation,
  transparent niche scoring from user numbers, Spanish seeds,
  royalty estimate, metadata checklist — see docs/market.md.

## Explicitly out of scope
- Uploading files to any service. PrintGuard stays fully local.
- Scraping Amazon or inventing sales/rank/search-volume data. Market
  research stays manual; PrintGuard only computes from user inputs.
- Guaranteeing acceptance by Amazon KDP or any other print provider.
- Replacing a professional prepress workflow (e.g. Acrobat Preflight).

Have a use case? Open a feature request — real publisher workflows drive
this list.


## Visual preflight development

- Experimental local raster metrics and exact duplicate candidates implemented
  in the next development cycle. Remaining: near-duplicate review, visual
  geometry overlays, validated contour/line-art analysis, and before/after
  rendering comparison. Do not advertise them until tested on representative
  original books and physical proofs.
