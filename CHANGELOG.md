# Changelog

All notable changes to this project will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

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
