# Changelog

All notable changes to this project will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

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
