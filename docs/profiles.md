# Profiles

A profile is a set of generic print expectations. Built-ins:

| Profile | Trim (in) | Bleed (in) | BleedBox | Min DPI | Embedded fonts |
|---|---|---|---|---|---|
| `generic` | — | 0 | — | 150 | required |
| `interior-bw` | 6 × 9 | 0 | — | 300 | required |
| `coloring-book` | 8.5 × 11 | 0.125 | warning if missing | 300 | required |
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
