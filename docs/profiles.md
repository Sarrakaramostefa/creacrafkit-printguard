# Profiles

A profile is a set of generic print expectations. Built-ins:

| Profile | Trim (in) | Bleed (in) | BleedBox | Min DPI | Embedded fonts |
|---|---|---|---|---|---|
| `generic` | — | 0 | — | 150 | required |
| `interior-bw` | 6 × 9 | 0 | — | 300 | required |
| `coloring-book` | 8.5 × 11 | 0.125 | warning if missing | 300 | required |
| `kdp-paperback` | `--trim` | 0.125 (3 edges) | warning if missing | 300 | required |
| `kdp-paperback-rtl` | `--trim` | 0.125 (3 edges) | warning if missing | 300 | required |
| `kdp-cover` | `--trim` + `--page-count` | 0.125 | warning if missing | 300 | required |
| `cover` | — (use `--trim`) | 0.125 | error if missing | 300 | required |

These presets use common sizes for convenience. They are **not** Amazon KDP's
or any other provider's official specification and do not guarantee
acceptance. Cover width depends on page count, paper, and spine width, which
is why `cover` enforces no fixed trim.

## Custom JSON profile

```json
{
  "name": "a4-activity-book",
  "description": "A4 activity book with bleed",
  "trim_width_in": 8.27,
  "trim_height_in": 11.69,
  "tolerance_in": 0.02,
  "bleed_in": 0.125,
  "require_bleed_box": false,
  "min_image_dpi": 300,
  "require_embedded_fonts": true,
  "allow_mixed_page_sizes": false,
  "max_file_size_mb": 200,
  "max_pages": 2000
}
```

Rules: unknown keys are rejected; `trim_width_in`/`trim_height_in` must be
set together or both `null`; numbers must be positive where applicable.
CLI flags (`--trim`, `--bleed-in`, …) override profile values for one run.

## KDP profiles (v0.2.0)

Rules verified 2027-01-01 against KDP's official help
(<https://kdp.amazon.com/en_US/help/topic/GVBQ3CMEQW3W2VL6> and the cover
calculator). KDP changes specifications; confirm in Print Previewer.

- Interior bleed: 0.125 in on top, bottom and outside edges only; page
  size = trim + 0.125 in width, + 0.25 in height (8.5x11 trim ->
  8.625x11.25 page). Trim is inferred from such pages.
- Minimum 24 pages; odd counts warn (KDP rounds up to even).
- Gutter: 0.375 in (24-150 pp), 0.5 (151-300), 0.625 (301-500),
  0.75 (501-700), 0.875 (701-828). Outside margins: 0.375 in with bleed.
- Spine: pages x paper factor (white 0.002252, cream 0.0025,
  groundwood 0.00235, standard-color 0.002252, premium-color 0.002347).
  Full cover = 0.25 + 2x trim width + spine, height = trim + 0.25.
- Spine text needs >= 79 pages and 0.0625 in clearance each side.

```bash
printguard check book.pdf --profile kdp-paperback --trim 8.5x11
printguard check cover.pdf --profile kdp-cover --trim 8.5x11 --page-count 100 --paper white --spine-text
printguard spine --pages 300 --paper cream --trim 6x9
```

## Content geometry (v0.4.0)

`content_geometry` (bool), `safe_margin_in` and `gutter_margin_in`
(numbers or `null`) are profile keys; `--content-geometry` /
`--no-content-geometry` override per run. Default on only for
`kdp-paperback`, where margins follow the verified KDP rules above.
`kdp-cover` stays off (wraparound/spine geometry is not interior
geometry) and `coloring-book` stays off (art often bleeds
intentionally); enable explicitly when wanted. For non-KDP profiles,
unset margins default to heuristics (safe 0.375 in with bleed /
0.25 in without, gutter 0.375 in) and are labelled as such in reports;
setting both margins labels them `custom`. See
[checks.md](checks.md#content-geometry-v040).

## Page checks (v0.5.0)

`crop_mark_check`, `blank_page_check`, `white_border_check` and
`single_sided` (bools) plus `single_sided_start_page` (positive
integer, default 1) are profile keys; `--crop-marks` /
`--blank-pages` / `--white-border` / `--single-sided` (and
`--no-...` forms, `--single-sided-start PAGE`) override per run.
Crop/blank/white-border default on for `kdp-paperback` and
`coloring-book`; white-border only runs when `bleed_in > 0`.
Single-sided is opt-in everywhere: it is a coloring-book production
recommendation, not a provider rule. See
[checks.md](checks.md#page-checks-v050).

## Color check (v0.6.0)

`color_check` (bool), `min_font_pt` and `min_line_pt` (numbers or
`null` to disable that threshold; defaults 7 and 0.75) are profile
keys; `--color-check` / `--no-color-check`, `--min-font-pt PT` and
`--min-line-pt PT` (0 disables) override per run. Default on for
`kdp-paperback`, `kdp-cover` and `coloring-book`. The 7 pt / 0.75 pt
defaults are KDP's verified minimums (2027-01-01); on non-KDP
profiles, or when changed, findings are labelled heuristic. See
[checks.md](checks.md#color-check-v060).

## Arabic / RTL (v0.7.0)

`rtl` (bool) is a profile key; `--rtl` / `--no-rtl` override per
run. It reverses pagination: odd pages left-hand (gutter right),
even pages right-hand (gutter left), flipping the
content-geometry gutter side, the bleed outside edge and the
insufficient-bleed inside edge. Arabic script detection always
runs regardless; `rtl` additionally enables the metadata and
page-order findings. `kdp-paperback-rtl` is `kdp-paperback` with
`rtl: true`, for the RTL paperback languages KDP supports —
Hebrew, Yiddish and Japanese (verified 2027-01-01). Arabic is
eBook only on KDP and Arabic paperback publishing isn't currently
available, so there is deliberately no Arabic KDP paperback
profile; use `--rtl` with a generic/custom profile for Arabic
print with another provider. See [checks.md](checks.md#arabic--rtl-v070).
