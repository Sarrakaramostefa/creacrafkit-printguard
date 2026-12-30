# Roadmap

PrintGuard is an early MVP. Direction, in rough priority order:

## Near term
- Color-space checks (RGB vs CMYK) for images and vector content.
- Transparency / overprint warnings.
- PDF/X and PDF/A identification (reporting only, no conversion).
- Spine-width helper for cover profiles (page count + paper type inputs).

## Medium term
- Optional `--fix` for safe, lossless metadata/box fixes (never rewriting
  page content silently).
- Watch mode for a folder during book production.
- Machine-readable rule catalogue so other tools can consume check codes.

## Explicitly out of scope
- Uploading files to any service. PrintGuard stays fully local.
- Guaranteeing acceptance by Amazon KDP or any other print provider.
- Replacing a professional prepress workflow (e.g. Acrobat Preflight).

Have a use case? Open a feature request — real publisher workflows drive
this list.
