"""Command-line interface.

Exit codes (stable, intended for CI):
  0  checks passed (warnings allowed unless --strict-warnings)
  1  one or more check errors were found
  2  usage or input error (bad arguments, missing files, bad profile)
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Optional, Sequence

from . import __version__
from .checker import check_pdf
from .profiles import BUILTIN_PROFILES, ProfileError, load_profile
from .report import render_html, render_json, render_text

EXIT_OK = 0
EXIT_CHECK_ERRORS = 1
EXIT_USAGE = 2

_TRIM_RE = re.compile(
    r"^\s*([0-9]*\.?[0-9]+)\s*x\s*([0-9]*\.?[0-9]+)\s*(in|mm)?\s*$",
    re.IGNORECASE,
)


def parse_trim(value: str) -> tuple[float, float]:
    """Parse '8.5x11', '8.5x11in' or '216x279mm' into inches."""
    match = _TRIM_RE.match(value)
    if not match:
        raise argparse.ArgumentTypeError(
            f"invalid trim size '{value}' (expected e.g. 8.5x11 or 216x279mm)")
    width, height = float(match.group(1)), float(match.group(2))
    if (match.group(3) or "in").lower() == "mm":
        width, height = width / 25.4, height / 25.4
    if width <= 0 or height <= 0:
        raise argparse.ArgumentTypeError("trim size must be positive")
    return width, height


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="printguard",
        description="Local PDF preflight checks for print publishing. "
                    "Files never leave your machine.",
    )
    parser.add_argument("--version", action="version",
                        version=f"printguard {__version__}")
    sub = parser.add_subparsers(dest="command")

    check = sub.add_parser("check", help="Check one or more PDF files.")
    check.add_argument("paths", nargs="+",
                       help="PDF files and/or directories (directories are "
                            "scanned for *.pdf).")
    check.add_argument(
        "--profile", default="generic",
        help="Built-in profile (%s) or path to a JSON profile file. "
             "Default: generic." % ", ".join(sorted(BUILTIN_PROFILES)))
    check.add_argument("--trim", type=parse_trim, metavar="WxH",
                       help="Target trim size, e.g. 8.5x11 or 216x279mm.")
    check.add_argument("--tolerance-in", type=float, default=None,
                       help="Allowed trim-size deviation in inches.")
    check.add_argument("--bleed-in", type=float, default=None,
                       help="Required bleed beyond trim, in inches.")
    check.add_argument("--min-dpi", type=float, default=None,
                       help="Minimum effective image DPI (0 disables).")
    check.add_argument("--max-file-size-mb", type=float, default=None,
                       help="Refuse to parse files larger than this (MiB).")
    check.add_argument("--max-pages", type=int, default=None,
                       help="Maximum pages to inspect per file.")
    check.add_argument("--recursive", action="store_true",
                       help="Scan directories recursively.")
    check.add_argument("--format", choices=("text", "json", "html"),
                       default="text", help="Report format (default: text).")
    check.add_argument("--output", "-o", default=None,
                       help="Write the report to this file instead of stdout.")
    check.add_argument("--strict-warnings", action="store_true",
                       help="Exit 1 when warnings are found, not only errors.")
    check.add_argument(
        "--password-env", default="PRINTGUARD_PDF_PASSWORD",
        help="Environment variable holding a PDF password, if needed. "
             "Passwords are never accepted as plain CLI arguments.")

    check.add_argument("--page-count", type=int, default=None,
                       help="Interior page count (KDP cover checks).")
    check.add_argument("--paper", default=None,
                       help="Interior paper: white, cream, groundwood, "
                            "standard-color, premium-color.")
    check.add_argument("--spine-text", action="store_true",
                       help="Cover has spine text (KDP requires >= 79 pages).")
    spine = sub.add_parser("spine", help="KDP spine/cover size calculator.")
    spine.add_argument("--pages", type=int, required=True)
    spine.add_argument("--paper", default="white")
    spine.add_argument("--trim", type=parse_trim, default=(6.0, 9.0),
                       metavar="WxH", help="Trim size, default 6x9.")
    spine.add_argument("--format", choices=("text", "json"), default="text")
    profiles = sub.add_parser("profiles", help="List built-in profiles.")
    profiles.add_argument("--format", choices=("text", "json"), default="text")
    return parser


def _expand_paths(raw_paths: Sequence[str], recursive: bool,
                  errors: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in raw_paths:
        path = Path(raw)
        if path.is_dir():
            # Case-insensitive extension match (.pdf/.PDF/.Pdf) on every
            # platform. Symlinked subdirectories are not followed.
            candidates = path.rglob("*") if recursive else path.iterdir()
            found = sorted(
                (p for p in candidates
                 if p.is_file() and p.suffix.lower() == ".pdf"),
                key=lambda p: (str(p).lower(), str(p)))
            if not found:
                errors.append(f"no PDF files found in directory: {path.name}")
            files.extend(found)
        elif path.is_file():
            files.append(path)
        else:
            errors.append(f"input not found: {path.name}")
    # The same file passed twice (or via both a directory and a path)
    # is checked and counted once.
    seen: set[str] = set()
    unique: list[Path] = []
    for path in files:
        key = str(path.resolve())
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help(sys.stderr)
        return EXIT_USAGE

    if args.command == "profiles":
        if args.format == "json":
            import json
            print(json.dumps(
                {name: p.to_dict() for name, p in BUILTIN_PROFILES.items()},
                indent=2))
        else:
            for name, profile in BUILTIN_PROFILES.items():
                print(f"{name}: {profile.description}")
        return EXIT_OK

    if args.command == "spine":
        from .kdp import full_cover_size_in, gutter_margin_in
        try:
            result = full_cover_size_in(args.trim[0], args.trim[1],
                                        args.pages, args.paper)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USAGE
        result["gutter_margin_in"] = gutter_margin_in(args.pages)
        if args.format == "json":
            import json
            print(json.dumps(result, indent=2))
        else:
            print(f"Spine: {result['spine_width_in']:g} in "
                  f"({result['spine_width_mm']:g} mm) for {args.pages} pages "
                  f"on {args.paper} paper")
            print(f"Full cover: {result['cover_width_in']:g} x "
                  f"{result['cover_height_in']:g} in "
                  f"({result['cover_width_mm']:g} x {result['cover_height_mm']:g} mm)")
            print(f"Spine text allowed: {result['spine_text_allowed']} "
                  f"(needs >= 79 pages, 0.0625 in clearance each side)")
            print(f"Gutter margin: {result['gutter_margin_in']} in")
            print(f"Source: {result['source_url']} "
                  f"(checked {result['source_checked']})")
        return EXIT_OK

    # --- check -------------------------------------------------------------
    try:
        profile = load_profile(args.profile)
    except ProfileError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE

    if args.trim is not None:
        profile.trim_width_in, profile.trim_height_in = args.trim
    if args.tolerance_in is not None:
        profile.tolerance_in = args.tolerance_in
    if args.bleed_in is not None:
        profile.bleed_in = args.bleed_in
    if args.min_dpi is not None:
        if args.min_dpi < 0:
            print("error: --min-dpi must not be negative "
                  "(use 0 to disable the DPI check)", file=sys.stderr)
            return EXIT_USAGE
        profile.min_image_dpi = args.min_dpi if args.min_dpi > 0 else None
    if args.max_file_size_mb is not None:
        profile.max_file_size_mb = args.max_file_size_mb
    if args.max_pages is not None:
        profile.max_pages = args.max_pages
    if args.page_count is not None:
        profile.page_count = args.page_count
    if args.paper is not None:
        profile.paper = args.paper
    if args.spine_text:
        profile.spine_text = True
    try:
        profile.validate()
    except ProfileError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE

    input_errors: list[str] = []
    files = _expand_paths(args.paths, args.recursive, input_errors)
    for message in input_errors:
        print(f"error: {message}", file=sys.stderr)
    if not files:
        return EXIT_USAGE

    if args.output:
        # Never destroy an input (or the profile file) by writing the
        # report over it -- including via symlink or hard link.
        output_path = Path(args.output)
        protected = list(files)
        profile_path = Path(args.profile)
        if profile_path.is_file():
            protected.append(profile_path)
        for candidate in protected:
            same = output_path.resolve() == candidate.resolve()
            if not same and output_path.exists() and candidate.exists():
                try:
                    same = os.path.samefile(output_path, candidate)
                except OSError:
                    same = False
            if same:
                print(f"error: report output would overwrite input file: "
                      f"{candidate.name}", file=sys.stderr)
                return EXIT_USAGE

    password = os.environ.get(args.password_env) or None
    reports = [check_pdf(path, profile, password=password) for path in files]

    renderers = {"text": render_text, "json": render_json, "html": render_html}
    output = renderers[args.format](reports, profile)
    if args.output:
        try:
            Path(args.output).write_text(output, encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot write report file: "
                  f"{Path(args.output).name} ({exc.strerror or exc})",
                  file=sys.stderr)
            return EXIT_USAGE
    else:
        try:
            sys.stdout.write(output)
        except BrokenPipeError:
            # e.g. `printguard check ... | head`: exit quietly instead
            # of dumping a traceback.
            try:
                sys.stdout.close()
            except Exception:
                pass
            return EXIT_USAGE

    if input_errors:
        return EXIT_USAGE
    totals = [r.counts() for r in reports]
    if any(t["error"] for t in totals):
        return EXIT_CHECK_ERRORS
    if args.strict_warnings and any(t["warning"] for t in totals):
        return EXIT_CHECK_ERRORS
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
