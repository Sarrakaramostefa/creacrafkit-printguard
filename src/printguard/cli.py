"""Command-line interface.

Exit codes (stable, intended for CI):
  0  checks passed (warnings allowed unless --strict-warnings);
     for fix, the copy was written (or planned, --dry-run) and its
     re-check has no errors
  1  one or more check errors were found (for fix, the copy was
     still written but its re-check has errors)
  2  usage or input error (bad arguments, missing files, bad
     profile; for fix, a refusal -- no output written or modified)
"""

from __future__ import annotations

import argparse
import math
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
    if not all(math.isfinite(v) and v > 0 for v in (width, height)):
        raise argparse.ArgumentTypeError("trim size must be finite and positive")
    return width, height


def _add_fix_options(parser: argparse.ArgumentParser) -> None:
    """Options shared by `fix` and `check --fix` (v0.9.0)."""
    parser.add_argument(
        "--title", default=None,
        help="Set document-info Title (empty value removes it).")
    parser.add_argument(
        "--author", default=None,
        help="Set document-info Author (empty value removes it).")
    parser.add_argument(
        "--subject", default=None,
        help="Set document-info Subject (empty value removes it).")
    parser.add_argument(
        "--keywords", default=None,
        help="Set document-info Keywords (empty value removes it).")
    parser.add_argument(
        "--creator", default=None,
        help="Set document-info Creator (default: 'CreaCrafKit "
             "PrintGuard <version>' provenance; empty removes it).")
    parser.add_argument(
        "--producer", default=None,
        help="Set document-info Producer (only changed when "
             "supplied; empty value removes it).")
    parser.add_argument(
        "--strip-metadata", action="store_true",
        help="Remove all document-info metadata and the XMP "
             "/Metadata stream (KDP asks for no metadata). Cannot "
             "be combined with --title/--author/etc.")
    parser.add_argument(
        "--keep-cropbox", action="store_true",
        help="Leave an existing CropBox untouched (default: set "
             "CropBox to the new BleedBox so bleed is not cropped "
             "away).")
    parser.add_argument(
        "--no-boxes", action="store_true",
        help="Metadata-only fix: do not change TrimBox/BleedBox/"
             "CropBox (no --trim needed).")
    parser.add_argument(
        "--force", action="store_true",
        help="Overwrite an existing output file. Never allows "
             "overwriting the input file.")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Print the planned box/metadata changes and write "
             "nothing (-o is optional with --dry-run).")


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
                       help="Write a new report file instead of stdout.")
    check.add_argument("--overwrite-report", action="store_true",
                       help="Explicitly replace an existing report; never an input/profile.")
    check.add_argument("--strict-warnings", action="store_true",
                       help="Exit 1 when warnings are found, not only errors.")
    check.add_argument(
        "--password-env", default="PRINTGUARD_PDF_PASSWORD",
        help="Environment variable holding a PDF password, if needed. "
             "Passwords are never accepted as plain CLI arguments.")

    check.add_argument("--page-count", type=int, default=None,
                       help="Interior page count (cover checks).")
    check.add_argument("--paper", default=None,
                       help="Interior paper: white, cream, groundwood, "
                            "standard-color, premium-color.")
    check.add_argument("--spine-text", action="store_true",
                       help="Cover has spine text (KDP paperback >= 79 "
                            "pages; IngramSpark paperback >= 48; "
                            "KDP hardcover not verified).")
    check.add_argument("--content-geometry", dest="content_geometry",
                       action="store_true", default=None,
                       help="Measure text/image/path positions against "
                            "trim, safe margin and gutter (default on "
                            "for kdp-paperback, kdp-hardcover and "
                            "ingramspark; heuristic margins for "
                            "other profiles).")
    check.add_argument("--no-content-geometry", dest="content_geometry",
                       action="store_false", default=None,
                       help="Disable the content-geometry check.")
    for flag, dest, help_text in (
            ("crop-marks", "crop_mark_check",
             "Detect probable crop/trim marks at page corners and "
             "the trim + 0.5 in crop-mark export size pattern "
             "(default on for kdp-paperback and coloring-book)."),
            ("blank-pages", "blank_page_check",
             "Detect blank pages and consecutive blank runs "
             "(KDP limits: 4 beginning/middle, 10 end; default on "
             "for kdp-paperback and coloring-book)."),
            ("white-border", "white_border_check",
             "Warn when substantial art stops short of every bleed "
             "edge with a uniform white frame (bleed profiles only; "
             "default on for kdp-paperback and coloring-book)."),
            ("single-sided", "single_sided",
             "Check the single-sided coloring pattern: art page "
             "alternating with blank verso (heuristic "
             "recommendation, not a KDP rule; opt-in).")):
        check.add_argument("--" + flag, dest=dest, action="store_true",
                           default=None, help=help_text)
        check.add_argument("--no-" + flag, dest=dest,
                           action="store_false", default=None,
                           help="Disable the --%s check." % flag)
    check.add_argument("--color-check", dest="color_check",
                       action="store_true", default=None,
                       help="Color-space inventory (RGB/CMYK/gray/"
                            "ICC/spot), transparency/overprint, "
                            "small-text and thin-line warnings "
                            "(default on for kdp-paperback, kdp-cover, "
                            "kdp-hardcover(-cover), "
                            "ingramspark(-cover) and coloring-book).")
    check.add_argument("--no-color-check", dest="color_check",
                       action="store_false", default=None,
                       help="Disable the color check.")
    check.add_argument("--min-font-pt", type=float, default=None,
                       metavar="PT",
                       help="Small-text threshold in points "
                            "(default 7, the verified KDP minimum; "
                            "0 disables). Setting it enables the "
                            "color check unless --no-color-check.")
    check.add_argument("--min-line-pt", type=float, default=None,
                       metavar="PT",
                       help="Thin-line threshold in points "
                            "(default 0.75, the verified KDP "
                            "minimum; 0 disables). Setting it "
                            "enables the color check unless "
                            "--no-color-check.")
    check.add_argument("--rtl", dest="rtl", action="store_true",
                       default=None,
                       help="Right-to-left book: odd pages are "
                            "left-hand (gutter on the right), even "
                            "pages right-hand; reverses gutter/bleed "
                            "sides and enables RTL metadata/page-"
                            "order findings. Arabic script detection "
                            "always runs. Default on for "
                            "kdp-paperback-rtl (KDP RTL paperback: "
                            "Hebrew/Yiddish/Japanese only; Arabic "
                            "paperback isn't available on KDP).")
    check.add_argument("--no-rtl", dest="rtl", action="store_false",
                       default=None,
                       help="Left-to-right pagination (default "
                            "except kdp-paperback-rtl).")
    check.add_argument("--single-sided-start", type=int, default=None,
                       metavar="PAGE",
                       help="First art page of the single-sided "
                            "pattern (default 1; use to skip front "
                            "matter).")
    check.add_argument(
        "--fix", action="store_true",
        help="Fix safe box/metadata issues on a NEW copy instead "
             "of only checking: requires exactly one input file "
             "and -o OUTPUT.pdf for the fixed copy (the report "
             "goes to stdout; --format text|json). Equivalent to "
             "the fix subcommand; the input is never overwritten.")
    _add_fix_options(check)

    fix = sub.add_parser(
        "fix",
        help="Write a NEW copy with deterministic TrimBox/BleedBox/"
             "CropBox and metadata fixes; the input is never "
             "overwritten. Example: printguard fix book.pdf "
             "-o book-fixed.pdf --profile kdp-paperback "
             "--trim 8.5x11 --strip-metadata")
    fix.add_argument("input", help="Input PDF file (never modified).")
    fix.add_argument(
        "--output", "-o", default=None,
        help="Fixed copy to write (required unless --dry-run). "
             "Must differ from the input; an existing file is "
             "refused unless --force.")
    fix.add_argument(
        "--profile", default="generic",
        help="Built-in profile (%s) or path to a JSON profile "
             "file. Default: generic."
             % ", ".join(sorted(BUILTIN_PROFILES)))
    fix.add_argument(
        "--trim", type=parse_trim, metavar="WxH",
        help="Target trim size, e.g. 8.5x11 or 216x279mm. For "
             "cover profiles this is the full cover/spread "
             "trim-box size, except kdp-cover with --page-count, "
             "where it is the book trim and the wraparound size "
             "is computed.")
    fix.add_argument("--bleed-in", type=float, default=None,
                     help="Bleed beyond trim, in inches "
                          "(default: profile value).")
    fix.add_argument("--rtl", dest="rtl", action="store_true",
                     default=None,
                     help="Right-to-left book: gutter on the right "
                          "on odd pages (reverses interior bleed "
                          "geometry).")
    fix.add_argument("--no-rtl", dest="rtl", action="store_false",
                     default=None,
                     help="Left-to-right pagination.")
    fix.add_argument("--page-count", type=int, default=None,
                     help="Interior page count (kdp-cover spine/"
                          "wraparound computation).")
    fix.add_argument("--paper", default=None,
                     help="Interior paper for kdp-cover: white, "
                          "cream, groundwood, standard-color, "
                          "premium-color.")
    fix.add_argument("--max-file-size-mb", type=float, default=None,
                     help="Refuse to parse files larger than this "
                          "(MiB).")
    fix.add_argument("--max-pages", type=int, default=None,
                     help="Refuse files with more pages than this "
                          "(fix never processes only some pages).")
    fix.add_argument("--format", choices=("text", "json"),
                     default="text",
                     help="Fix report format (default: text).")
    fix.add_argument("--strict-warnings", action="store_true",
                     help="Exit 1 when the re-check has warnings, "
                          "not only errors.")
    fix.add_argument(
        "--password-env", default="PRINTGUARD_PDF_PASSWORD",
        help="Environment variable holding a PDF password, if "
             "needed. Encrypted input produces an unencrypted "
             "copy, with a warning.")
    _add_fix_options(fix)

    spine = sub.add_parser(
        "spine",
        help="KDP paperback spine/cover size calculator. Hardcover "
             "and IngramSpark spine factors are not published on "
             "the providers' public help pages (checked "
             "2027-01-01), so --binding hardcover/ingramspark "
             "explains where to get exact dimensions instead of "
             "computing from an invented factor.")
    spine.add_argument("--pages", type=int, required=True)
    spine.add_argument("--paper", default="white")
    spine.add_argument("--trim", type=parse_trim, default=(6.0, 9.0),
                       metavar="WxH", help="Trim size, default 6x9.")
    spine.add_argument("--format", choices=("text", "json"), default="text")
    spine.add_argument("--binding",
                       choices=("paperback", "hardcover", "ingramspark"),
                       default="paperback",
                       help="Binding (default paperback). Hardcover/"
                            "IngramSpark: no verified spine factor; "
                            "use the provider template generator.")
    profiles = sub.add_parser("profiles", help="List built-in profiles.")
    profiles.add_argument("--format", choices=("text", "json"), default="text")

    from .visual import add_visual_parser
    add_visual_parser(sub)

    market = sub.add_parser(
        "market",
        help="Optional offline market-research companion (calendar, "
             "keywords, niche scoring from your own numbers).")
    msub = market.add_subparsers(dest="market_command")
    m_markets = msub.add_parser("markets", help="List KDP marketplaces.")
    m_markets.add_argument("--format", choices=("text", "json"),
                           default="text")
    m_cal = msub.add_parser("calendar",
                            help="Occasion calendar with publish-by dates.")
    m_cal.add_argument("--market", default="US",
                       help="Marketplace code, e.g. US, ES, MX, FR, DE.")
    m_cal.add_argument("--year", type=int, required=True)
    m_cal.add_argument("--lead-days", type=int, default=None,
                       help="Single publish-by lead time in days "
                            "(default: 60-90 day range).")
    m_cal.add_argument("--format", choices=("text", "json"), default="text")
    m_kw = msub.add_parser("keywords",
                           help="Validate backend keyword phrases.")
    m_kw.add_argument("--title", default="",
                      help="Book title (words in it are wasted in slots).")
    m_kw.add_argument("--lang", default="en",
                      help="Banned-term list language: en, es, fr, de.")
    m_kw.add_argument("--format", choices=("text", "json"), default="text")
    m_kw.add_argument("phrases", nargs="+",
                      help="One quoted phrase per backend slot (max 7).")
    m_niche = msub.add_parser(
        "niche", help="Score a niche from numbers you researched.")
    m_niche.add_argument("--demand", type=float, required=True,
                         help="Your demand rating, 0-10.")
    m_niche.add_argument("--competition", type=int, required=True,
                         help="Search results you counted.")
    m_niche.add_argument("--avg-price", type=float, required=True)
    m_niche.add_argument("--avg-reviews", type=float, required=True,
                         help="Average reviews of top results you saw.")
    m_niche.add_argument("--seasonality", type=float, default=5.0,
                         help="0-10; 10 = sells all year.")
    m_niche.add_argument("--difficulty", type=float, default=5.0,
                         help="0-10; 10 = hardest to produce well.")
    m_niche.add_argument("--series", type=float, default=5.0,
                         help="Series potential, 0-10.")
    m_niche.add_argument("--format", choices=("text", "json"),
                         default="text")
    m_seeds = msub.add_parser(
        "seeds", help="Spanish keyword seed phrases to verify manually.")
    m_seeds.add_argument("--category", default=None)
    m_seeds.add_argument("--format", choices=("text", "json"),
                         default="text")
    m_roy = msub.add_parser("royalty",
                            help="Paperback royalty estimate.")
    m_roy.add_argument("--price", type=float, required=True)
    m_roy.add_argument("--print-cost", type=float, required=True,
                       help="From KDP's calculator for your book/market.")
    m_roy.add_argument("--rate", type=float, default=0.60,
                       help="Royalty rate as a fraction: 0.60 at/above "
                            "your marketplace price threshold, 0.50 "
                            "below it, 0.40 Expanded Distribution.")
    m_roy.add_argument("--format", choices=("text", "json"), default="text")
    m_check = msub.add_parser("checklist",
                              help="Pre-publish metadata checklist.")
    m_check.add_argument("--format", choices=("text", "json"),
                         default="text")
    return parser


def _run_market(args) -> int:
    import json

    from . import market as market_mod

    def emit(payload, text_lines):
        if args.format == "json":
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            for line in text_lines:
                print(line)

    try:
        if args.market_command == "markets":
            rows = market_mod.list_markets()
            emit({"markets": rows},
                 ["%s  %-16s %-16s %-16s %s  %s" % (
                     r["code"], r["country"], r["domain"], r["language"],
                     r["currency"],
                     "+".join(name for name, ok in
                              (("ebook", r["ebook"]),
                               ("paperback", r["paperback"])) if ok))
                  for r in rows])
            return EXIT_OK
        if args.market_command == "calendar":
            result = market_mod.occasion_calendar(
                args.market, args.year, lead_days=args.lead_days)
            lines = ["Occasion calendar: %s (%s, %s) %d" % (
                result["market"]["country"], result["market"]["domain"],
                result["market"]["currency"], result["year"])]
            for occ in result["occasions"]:
                window = ("..%s" % occ["window_end"]
                          if occ["window_end"] else "")
                lines.append(
                    "%s%s  %-42s publish by %s..%s  [%s]" % (
                        occ["date"], window, occ["name"],
                        occ["publish_by_early"], occ["publish_by_latest"],
                        occ["local_name"]))
                if occ["note"]:
                    lines.append("    %s" % occ["note"])
            lines.append(result["note"])
            emit(result, lines)
            return EXIT_OK
        if args.market_command == "keywords":
            result = market_mod.validate_keywords(
                args.title, args.phrases, language=args.lang)
            lines = ["Keyword check: %d slot(s), %d error(s), "
                     "%d warning(s)" % (len(result["slots"]),
                                        result["errors"],
                                        result["warnings"])]
            for iss in result["issues"]:
                slot = ("slot %d" % iss["slot"]) if iss["slot"] else "all"
                lines.append("  [%s] %s: %s" % (iss["level"], slot,
                                                 iss["message"]))
            lines.append(result["disclaimer"])
            emit(result, lines)
            return EXIT_OK if result["ok"] else EXIT_CHECK_ERRORS
        if args.market_command == "niche":
            result = market_mod.niche_score(
                demand=args.demand, competition=args.competition,
                avg_price=args.avg_price, avg_reviews=args.avg_reviews,
                seasonality=args.seasonality, difficulty=args.difficulty,
                series_potential=args.series)
            lines = ["Niche score: %.1f/100 (grade %s)"
                     % (result["score"], result["grade"])]
            lines += ["  " + line for line in result["explanation"]]
            lines += ["  warning: " + w for w in result["warnings"]]
            lines.append(result["disclaimer"])
            emit(result, lines)
            return EXIT_OK
        if args.market_command == "seeds":
            result = market_mod.spanish_seeds(args.category)
            lines = ["Spanish seed phrases (verify via autocomplete on "
                     "amazon.es / amazon.com.mx):"]
            for category, phrases in result["seeds"].items():
                lines.append("[%s]" % category)
                lines += ["  " + phrase for phrase in phrases]
            lines.append("Vocabulary ES vs MX:")
            lines += ["  %s: %s / %s" % (n["concept"], n["spain"],
                                         n["mexico"])
                      for n in result["vocabulary_notes"]]
            lines.append(result["note"])
            emit(result, lines)
            return EXIT_OK
        if args.market_command == "royalty":
            result = market_mod.royalty_estimate(
                args.price, args.print_cost, rate=args.rate)
            emit(result, [
                "Royalty per copy: %.2f (%.0f%% of %.2f - print cost %.2f)"
                % (result["royalty_per_copy"], result["rate"] * 100,
                   result["price"], result["print_cost"]),
                "Break-even price: %.2f" % result["break_even_price"],
                result["note"]])
            return EXIT_OK
        if args.market_command == "checklist":
            items = market_mod.METADATA_CHECKLIST
            emit({"checklist": items},
                 ["Pre-publish metadata checklist:"]
                 + ["  [ ] " + item for item in items])
            return EXIT_OK
    except ValueError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return EXIT_USAGE
    print("error: choose a market subcommand "
          "(markets, calendar, keywords, niche, seeds, royalty, checklist)",
          file=sys.stderr)
    return EXIT_USAGE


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


def _run_fix(args, profile, input_path: Path,
             output_path: Optional[Path]) -> int:
    """Shared runner for `fix` and `check --fix`."""
    from .fix import FixError, FixOptions, fix_pdf, render_fix_json, \
        render_fix_text

    if args.format not in ("text", "json"):
        print("error: fix reports support --format text|json only",
              file=sys.stderr)
        return EXIT_USAGE
    protected = []
    profile_path = Path(args.profile)
    if profile_path.is_file():
        protected.append(profile_path)
    options = FixOptions(
        title=args.title, author=args.author, subject=args.subject,
        keywords=args.keywords, creator=args.creator,
        producer=args.producer, strip_metadata=args.strip_metadata,
        keep_cropbox=args.keep_cropbox, no_boxes=args.no_boxes,
        force=args.force, dry_run=args.dry_run)
    password = os.environ.get(args.password_env) or None
    try:
        report = fix_pdf(input_path, output_path, profile,
                         password=password, options=options,
                         protected_paths=protected)
    except FixError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    output = (render_fix_json(report) if args.format == "json"
              else render_fix_text(report))
    try:
        sys.stdout.write(output)
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except Exception:
            pass
        return EXIT_USAGE
    if report["dry_run"]:
        return EXIT_OK
    after = report["recheck"]["after"]
    if after and after["issue_counts"]["error"]:
        return EXIT_CHECK_ERRORS
    if (getattr(args, "strict_warnings", False) and after
            and after["issue_counts"]["warning"]):
        return EXIT_CHECK_ERRORS
    return EXIT_OK


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help(sys.stderr)
        return EXIT_USAGE

    if args.command == "visual":
        from .visual import visual_cli
        return visual_cli(args)

    if args.command == "market":
        return _run_market(args)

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
        if args.binding != "paperback":
            where = ("KDP's cover calculator/template generator"
                     if args.binding == "hardcover" else
                     "IngramSpark's cover template generator")
            print(f"error: no verified {args.binding} spine factor "
                  "is published on the provider's public help pages "
                  "(checked 2027-01-01); PrintGuard will not invent "
                  f"one. Get exact dimensions from {where}.",
                  file=sys.stderr)
            return EXIT_USAGE
        from .kdp import full_cover_size_in, gutter_margin_in
        try:
            result = full_cover_size_in(args.trim[0], args.trim[1],
                                        args.pages, args.paper)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USAGE
        result["gutter_margin_in"] = gutter_margin_in(result["page_count"])
        if args.format == "json":
            import json
            print(json.dumps(result, indent=2))
        else:
            print(f"Spine: {result['spine_width_in']:g} in "
                  f"({result['spine_width_mm']:g} mm) for {result['page_count']} printed pages "
                  f"on {args.paper} paper")
            if result["requested_page_count"] != result["page_count"]:
                print(f"Requested pages: {result['requested_page_count']} "
                      "(rounded up to an even count)")
            if not result["page_count_limits_verified_for_trim"]:
                print("Note: trim-specific page limits not verified; "
                      "confirm with KDP's calculator.")
            print(f"Full cover: {result['cover_width_in']:g} x "
                  f"{result['cover_height_in']:g} in "
                  f"({result['cover_width_mm']:g} x {result['cover_height_mm']:g} mm)")
            print(f"Spine text allowed: {result['spine_text_allowed']} "
                  f"(needs >= 80 printed pages, 0.0625 in clearance each side)")
            print(f"Gutter margin: {result['gutter_margin_in']} in")
            print(f"Source: {result['source_url']} "
                  f"(checked {result['source_checked']})")
        return EXIT_OK

    if args.command == "fix":
        try:
            profile = load_profile(args.profile)
        except ProfileError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USAGE
        if args.trim is not None:
            profile.trim_width_in, profile.trim_height_in = args.trim
        if args.bleed_in is not None:
            profile.bleed_in = args.bleed_in
        if args.rtl is not None:
            profile.rtl = args.rtl
        if args.page_count is not None:
            profile.page_count = args.page_count
        if args.paper is not None:
            profile.paper = args.paper
        if args.max_file_size_mb is not None:
            profile.max_file_size_mb = args.max_file_size_mb
        if args.max_pages is not None:
            profile.max_pages = args.max_pages
        try:
            profile.validate()
        except ProfileError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USAGE
        return _run_fix(
            args, profile, Path(args.input),
            Path(args.output) if args.output else None)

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
        if not math.isfinite(args.min_dpi) or args.min_dpi < 0:
            print("error: --min-dpi must be finite and nonnegative "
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
    if args.content_geometry is not None:
        profile.content_geometry = args.content_geometry
    for dest in ("crop_mark_check", "blank_page_check",
                 "white_border_check", "single_sided"):
        value = getattr(args, dest)
        if value is not None:
            setattr(profile, dest, value)
    if args.rtl is not None:
        profile.rtl = args.rtl
    if args.single_sided_start is not None:
        profile.single_sided_start_page = args.single_sided_start
    if args.color_check is not None:
        profile.color_check = args.color_check
    elif args.min_font_pt is not None or args.min_line_pt is not None:
        profile.color_check = True
    for flag, dest in (("--min-font-pt", "min_font_pt"),
                       ("--min-line-pt", "min_line_pt")):
        value = getattr(args, dest)
        if value is not None:
            if not math.isfinite(value) or value < 0:
                print(f"error: {flag} must be finite and nonnegative "
                      "(use 0 to disable)", file=sys.stderr)
                return EXIT_USAGE
            setattr(profile, dest, value if value > 0 else None)
    try:
        profile.validate()
    except ProfileError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE

    fix_options_used = any(
        getattr(args, dest) is not None
        for dest in ("title", "author", "subject", "keywords",
                     "creator", "producer")) or any(
        getattr(args, dest)
        for dest in ("strip_metadata", "keep_cropbox", "no_boxes",
                     "force", "dry_run"))
    if fix_options_used and not args.fix:
        print("error: fix options (--title/--strip-metadata/--force/"
              "--dry-run/...) require --fix (or the fix subcommand)",
              file=sys.stderr)
        return EXIT_USAGE
    if args.overwrite_report and (args.fix or not args.output):
        print("error: --overwrite-report requires check -o without --fix",
              file=sys.stderr)
        return EXIT_USAGE
    if args.fix:
        if args.recursive or len(args.paths) != 1 \
                or not Path(args.paths[0]).is_file():
            print("error: check --fix requires exactly one input "
                  "PDF file (no directories or --recursive)",
                  file=sys.stderr)
            return EXIT_USAGE
        return _run_fix(
            args, profile, Path(args.paths[0]),
            Path(args.output) if args.output else None)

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
        if os.path.lexists(output_path) and not args.overwrite_report:
            print("error: report output already exists; use --overwrite-report",
                  file=sys.stderr)
            return EXIT_USAGE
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
            from .output_safety import write_report
            write_report(Path(args.output), output, replace=args.overwrite_report)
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
