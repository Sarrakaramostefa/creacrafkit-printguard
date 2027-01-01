"""Safe ``fix``: deterministic page-box / metadata fixes on a NEW copy.

v0.9.0. This is the only PrintGuard feature that writes a PDF, and it
is deliberately narrow:

- The input file is never opened for writing. The output must be a
  different path (symlink/hard-link aliases of the input are refused
  too), an existing output is refused unless ``--force`` is given,
  and ``--force`` still never allows overwriting the input.
- Only deterministic changes are made: ``/TrimBox``, ``/BleedBox``
  and ``/CropBox`` page-box entries, plus document-info metadata
  (Title/Author/Subject/Keywords/Creator/Producer) when supplied,
  the Creator provenance string, or ``--strip-metadata``. Page
  content streams, fonts and images are copied by pypdf's clone
  without intentional change; no content is moved, scaled, recoloured
  or re-encoded on purpose. Boxes cannot create bleed *content*: if
  the page has no bleed area, the BleedBox is clipped to the MediaBox
  and the report says so.
- The rewrite itself is not invisible: pypdf rebuilds the file, so
  object numbering, compression and overall structure may change even
  though the painted content should not. Proof the output (and run
  the provider's own previewer) before publishing. Encrypted input
  (opened with a password from an environment variable) produces an
  *unencrypted* output; that is warned about, never silent.
- ``--dry-run`` plans and reports every change without writing a file.

Box geometry (all derived from profile trim + bleed, per page):

- Interior profiles with three-edge bleed (KDP paperback/hardcover,
  IngramSpark): the trim is flush with the gutter (bind) edge of the
  bleed block and bleed extends on the outside, top and bottom edges.
  Odd pages are right-hand in left-to-right books (gutter left), even
  pages left-hand (gutter right); ``rtl`` reverses this. The
  trim+bleed block is centred in the page extent when the page is
  larger than trim+bleed (e.g. a crop-marks export), so an exact
  bleed page gets a gutter-flush trim and an oversize page keeps the
  block centred instead of guessing an offset.
- Cover profiles: bleed on all four sides, trim centred in the page
  extent. For ``kdp-cover`` with ``--page-count`` the trim box is the
  full wraparound cover (book trim x2 + spine) computed from the
  verified KDP paper factors; without a page count, ``--trim`` is
  taken as the full cover trim-box size itself. Hardcover/IngramSpark
  covers have no published spine formula, so ``--trim`` there is the
  full spread trim-box size from the provider template.
- Generic profiles: trim centred, bleed on all four sides.
- ``/BleedBox`` is the trim expanded by the bleed on the bleed edges,
  clipped to the ``/MediaBox``. ``/CropBox`` is set to the BleedBox
  (decision, v0.9.0) so the bleed area is actually visible/printable
  instead of being cropped away by a stale CropBox; pass
  ``--keep-cropbox`` to leave an existing CropBox untouched. The
  MediaBox and ArtBox are never changed.
- A page whose extent is smaller than the trim is refused: inventing
  a trim larger than the page would be a guess, not a fix. Use
  ``--no-boxes`` for a metadata-only fix on such a file.

Metadata: Title/Author/Subject/Keywords/Producer change only when
supplied (an empty value, e.g. ``--title ""``, removes that entry).
Creator is set to ``CreaCrafKit PrintGuard <version>`` as provenance
unless ``--creator`` supplies another value (empty removes it).
``--strip-metadata`` removes every document-info entry and the XMP
``/Metadata`` stream -- KDP asks for no metadata in submitted files.
XMP is otherwise preserved unchanged and the report warns that it may
contain older title/creator values; PrintGuard does not rewrite XMP.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Sequence

from . import __version__
from .checker import INTERIOR_3EDGE_PROVIDERS, check_pdf
from .geometry import _EDGE_MAP
from .profiles import Profile

POINTS_PER_INCH = 72.0
CREATOR_STRING = f"CreaCrafKit PrintGuard {__version__}"

# Issue codes the box fix is meant to reduce; counted before/after.
BOX_ISSUE_CODES = (
    "missing_mediabox",
    "missing_trimbox",
    "missing_bleedbox",
    "insufficient_bleed",
    "trim_size_mismatch",
    "invalid_page_size",
)
# Recheck codes meaning the written file is not a usable PDF at all:
# the temp file is discarded and no output is produced.
_FATAL_RECHECK_CODES = {
    "corrupt_pdf", "unreadable_file", "not_a_pdf", "no_pages",
    "encrypted_pdf", "empty_file", "missing_dependency",
}

_METADATA_FIELDS = (
    ("title", "/Title"),
    ("author", "/Author"),
    ("subject", "/Subject"),
    ("keywords", "/Keywords"),
    ("creator", "/Creator"),
    ("producer", "/Producer"),
)

_OPPOSITE = {"left": "right", "right": "left",
             "top": "bottom", "bottom": "top"}


class FixError(ValueError):
    """Refusal / input error for fix (CLI exit code 2, no output)."""


@dataclass
class FixOptions:
    title: Optional[str] = None
    author: Optional[str] = None
    subject: Optional[str] = None
    keywords: Optional[str] = None
    creator: Optional[str] = None
    producer: Optional[str] = None
    strip_metadata: bool = False
    keep_cropbox: bool = False
    no_boxes: bool = False
    force: bool = False
    dry_run: bool = False


def fix_mode(profile: Profile) -> str:
    """Box-geometry mode for a profile (see module docstring)."""
    if profile.provider in INTERIOR_3EDGE_PROVIDERS:
        return "interior-gutter-flush"
    if (profile.provider in ("kdp-cover", "kdp-hardcover-cover",
                             "ingramspark-cover")
            or profile.name == "cover"):
        return "cover-all-sides"
    return "generic-centered"


def _round_box(box: Optional[Sequence[float]]) -> Optional[list]:
    if box is None:
        return None
    return [round(float(v), 3) for v in box]


def _fmt_box(box: Optional[Sequence[float]]) -> str:
    if box is None:
        return "none"
    return "[" + " ".join(f"{float(v):g}" for v in box) + "]"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _same_file(a: Path, b: Path) -> bool:
    try:
        if a.resolve() == b.resolve():
            return True
    except OSError:
        pass
    if a.exists() and b.exists():
        try:
            return os.path.samefile(a, b)
        except OSError:
            return False
    return False


def plan_page_boxes(*, media: tuple, crop: Optional[tuple],
                    trim_width_in: float, trim_height_in: float,
                    bleed_in: float, mode: str, page_no: int,
                    rtl: bool = False, rotation: int = 0,
                    user_unit: float = 1.0,
                    tolerance_in: float = 0.02) -> dict:
    """Compute Trim/Bleed boxes for one page. Pure and deterministic.

    Coordinates are unrotated page space (points / UserUnit), matching
    the raw box entries. ``trim_width_in``/``trim_height_in`` are the
    *displayed* trim size; on 90/270-degree pages the unrotated trim
    rectangle swaps width/height and the gutter edge rotates with it.
    Raises FixError when the page extent is smaller than the trim.
    """
    if crop is not None:
        extent = (max(media[0], crop[0]), max(media[1], crop[1]),
                  min(media[2], crop[2]), min(media[3], crop[3]))
    else:
        extent = media
    if extent[2] <= extent[0] or extent[3] <= extent[1]:
        raise FixError(
            f"page {page_no}: CropBox does not intersect the MediaBox; "
            "refusing to guess box geometry")
    rotated = rotation % 360 in (90, 270)
    trim_w = (trim_height_in if rotated else trim_width_in) \
        * POINTS_PER_INCH / user_unit
    trim_h = (trim_width_in if rotated else trim_height_in) \
        * POINTS_PER_INCH / user_unit
    bleed = bleed_in * POINTS_PER_INCH / user_unit
    extent_w = extent[2] - extent[0]
    extent_h = extent[3] - extent[1]
    if extent_w < trim_w - 0.5 or extent_h < trim_h - 0.5:
        raise FixError(
            f"page {page_no}: page extent "
            f"{extent_w * user_unit / 72:.3f} x "
            f"{extent_h * user_unit / 72:.3f} in is smaller than the "
            f"target trim {trim_width_in:g} x {trim_height_in:g} in; "
            "refusing to set a TrimBox larger than the page "
            "(check --trim/--profile, or use --no-boxes for a "
            "metadata-only fix)")

    warnings: list[str] = []
    tol_pt = tolerance_in * POINTS_PER_INCH / user_unit

    def warn_short(available_pt: float, edge_label: str) -> None:
        if bleed_in > 0 and available_pt < bleed - tol_pt:
            warnings.append(
                f"page {page_no}: only "
                f"{max(available_pt, 0.0) * user_unit / 72:.3f} in of "
                f"page area beyond trim on the {edge_label} edge, less "
                f"than the {bleed_in:g} in bleed; BleedBox is clipped "
                "to the MediaBox and boxes cannot create bleed "
                "content that is not on the page")

    def warn_extra(extra_pt: float, axis_label: str) -> None:
        if extra_pt > tol_pt:
            warnings.append(
                f"page {page_no}: page is "
                f"{extra_pt * user_unit / 72:.3f} in larger than "
                f"trim+bleed on the {axis_label} axis; the trim+bleed "
                "block is centred in the page extent and the extra "
                "area falls outside the BleedBox/CropBox")

    gutter_edge: Optional[str] = None
    if mode == "interior-gutter-flush":
        # LTR: odd = right-hand (gutter left); RTL reverses it.
        gutter_display = "left" if (page_no % 2 == 1) != rtl else "right"
        inverse = {v: k for k, v in _EDGE_MAP[rotation % 360].items()}
        gutter_edge = inverse[gutter_display]
        bleed_edges = {"left", "right", "top", "bottom"} - {gutter_edge}
        if gutter_edge in ("left", "right"):
            # Main axis x: gutter flush, bleed outside. Perp axis y:
            # trim centred, bleed top/bottom.
            if extent_w >= trim_w + bleed:
                gutter_offset = (extent_w - (trim_w + bleed)) / 2
                warn_extra(extent_w - (trim_w + bleed), "width")
            else:
                gutter_offset = 0.0
                warn_short(extent_w - trim_w, "outside")
            perp_offset = (extent_h - trim_h) / 2
            warn_short(perp_offset, "top/bottom")
            warn_extra(extent_h - (trim_h + 2 * bleed), "height")
            if gutter_edge == "left":
                x0 = extent[0] + gutter_offset
            else:
                x0 = extent[2] - gutter_offset - trim_w
            y0 = extent[1] + perp_offset
        else:
            if extent_h >= trim_h + bleed:
                gutter_offset = (extent_h - (trim_h + bleed)) / 2
                warn_extra(extent_h - (trim_h + bleed), "height")
            else:
                gutter_offset = 0.0
                warn_short(extent_h - trim_h, "outside")
            perp_offset = (extent_w - trim_w) / 2
            warn_short(perp_offset, "outside")
            warn_extra(extent_w - (trim_w + 2 * bleed), "width")
            if gutter_edge == "bottom":
                y0 = extent[1] + gutter_offset
            else:
                y0 = extent[3] - gutter_offset - trim_h
            x0 = extent[0] + perp_offset
    else:
        bleed_edges = {"left", "right", "top", "bottom"}
        x0 = extent[0] + (extent_w - trim_w) / 2
        y0 = extent[1] + (extent_h - trim_h) / 2
        warn_short((extent_w - trim_w) / 2, "left/right")
        warn_short((extent_h - trim_h) / 2, "top/bottom")
        warn_extra(extent_w - (trim_w + 2 * bleed), "width")
        warn_extra(extent_h - (trim_h + 2 * bleed), "height")

    trim_box = (x0, y0, x0 + trim_w, y0 + trim_h)
    bleed_box = (
        trim_box[0] - (bleed if "left" in bleed_edges else 0.0),
        trim_box[1] - (bleed if "bottom" in bleed_edges else 0.0),
        trim_box[2] + (bleed if "right" in bleed_edges else 0.0),
        trim_box[3] + (bleed if "top" in bleed_edges else 0.0),
    )
    # Clip to the MediaBox: a BleedBox beyond the page creates no
    # printable bleed area.
    bleed_box = (max(bleed_box[0], media[0]), max(bleed_box[1], media[1]),
                 min(bleed_box[2], media[2]), min(bleed_box[3], media[3]))
    return {
        "extent_box": extent,
        "trim_box": trim_box,
        "bleed_box": bleed_box,
        "gutter_edge": gutter_edge,
        "bleed_edges": sorted(bleed_edges),
        "warnings": warnings,
    }


def _effective_trim(profile: Profile) -> tuple:
    """(trim_w_in, trim_h_in, source) for the box fix, or (None,None,_).

    For kdp-cover with a page count, --trim is the *book* trim (as in
    check) and the trim box is the full wraparound cover minus bleed.
    Otherwise the profile/CLI trim is the trim-box size itself; for
    cover profiles that means the full cover/spread size.
    """
    if profile.trim_width_in is None or profile.trim_height_in is None:
        return None, None, None
    if profile.provider == "kdp-cover" and profile.page_count:
        from .kdp import full_cover_size_in
        cover = full_cover_size_in(profile.trim_width_in,
                                   profile.trim_height_in,
                                   profile.page_count, profile.paper)
        return (cover["cover_width_in"] - 2 * profile.bleed_in,
                cover["cover_height_in"] - 2 * profile.bleed_in,
                "kdp_cover_computed_from_book_trim_page_count_paper")
    if profile.provider in ("kdp-cover", "kdp-hardcover-cover",
                            "ingramspark-cover") \
            or profile.name == "cover":
        return (profile.trim_width_in, profile.trim_height_in,
                "full_cover_trim_box_size")
    return (profile.trim_width_in, profile.trim_height_in,
            "profile_or_cli_trim")


def _metadata_plan(before: dict, xmp_present: bool,
                   options: FixOptions) -> dict:
    supplied = {key: getattr(options, attr)
                for attr, key in _METADATA_FIELDS
                if getattr(options, attr) is not None}
    if options.strip_metadata and supplied:
        raise FixError(
            "--strip-metadata cannot be combined with "
            "--title/--author/--subject/--keywords/--creator/--producer")
    changes: list[str] = []
    warnings: list[str] = []
    if options.strip_metadata:
        after: dict = {}
        if before:
            changes.append(
                "removed all document-info metadata "
                f"({len(before)} entr{'y' if len(before) == 1 else 'ies'}: "
                + ", ".join(sorted(before)) + ")")
        if xmp_present:
            changes.append("removed XMP /Metadata stream")
        if not changes:
            changes.append("metadata already empty; nothing to strip")
        return {"action": "strip", "before": before, "after": after,
                "xmp_present_before": xmp_present,
                "xmp_present_after": False,
                "changes": changes, "warnings": warnings}

    after = dict(before)
    for attr, key in _METADATA_FIELDS:
        value = getattr(options, attr)
        if value is None:
            if attr == "creator":
                value = CREATOR_STRING
            else:
                continue
        if value == "":
            if key in after:
                del after[key]
                changes.append(f"{key} removed")
        elif after.get(key) != value:
            after[key] = value
            changes.append(f"{key} set")
    if xmp_present:
        warnings.append(
            "XMP /Metadata stream preserved unchanged; it may contain "
            "older title/creator values that no longer match the "
            "document info (use --strip-metadata to remove both)")
    return {"action": "set" if supplied else "creator-provenance",
            "before": before, "after": after,
            "xmp_present_before": xmp_present,
            "xmp_present_after": xmp_present,
            "changes": changes, "warnings": warnings}


def _recheck_summary(report: Any) -> dict:
    box_counts = {code: 0 for code in BOX_ISSUE_CODES}
    for issue in report.issues:
        if issue.code in box_counts:
            box_counts[issue.code] += 1
    return {
        "status": report.status,
        "issue_counts": report.counts(),
        "box_issue_counts": box_counts,
        "box_issues_total": sum(box_counts.values()),
        "issues": [{"code": i.code, "severity": i.severity,
                    "page": i.page} for i in report.issues],
    }


def fix_pdf(input_path: Path, output_path: Optional[Path],
            profile: Profile, password: Optional[str] = None,
            options: Optional[FixOptions] = None,
            protected_paths: Sequence[Path] = ()) -> dict:
    """Plan/apply the fix; return the report dict. Raises FixError.

    On FixError no output file is created or modified (a pre-existing
    output protected by the no-force rule is left untouched).
    """
    options = options or FixOptions()
    profile.validate()
    if not math.isfinite(profile.bleed_in) or profile.bleed_in < 0:
        raise FixError("--bleed-in must be a finite number >= 0")
    input_path = Path(input_path)
    if not input_path.is_file():
        raise FixError(f"input not found: {input_path.name}")
    if output_path is None and not options.dry_run:
        raise FixError("an output file is required (-o OUTPUT.pdf); "
                       "use --dry-run to only print planned changes")
    warnings: list[str] = []
    if output_path is not None:
        output_path = Path(output_path)
        if _same_file(output_path, input_path):
            raise FixError(
                "output resolves to the input file; fix always writes "
                "a new copy and never overwrites its input "
                "(--force does not override this)")
        for protected in protected_paths:
            if _same_file(output_path, Path(protected)):
                raise FixError(
                    f"output would overwrite protected file: "
                    f"{Path(protected).name}")
        if output_path.is_dir():
            raise FixError(f"output is a directory: {output_path.name}")
        if not output_path.parent.is_dir():
            raise FixError(
                f"output directory does not exist: "
                f"{output_path.parent.name or output_path.parent}")
        if os.path.lexists(output_path) and not options.force:
            if options.dry_run:
                warnings.append(
                    f"output {output_path.name} already exists; a real "
                    "run would refuse without --force")
            else:
                raise FixError(
                    f"output already exists: {output_path.name} "
                    "(pass --force to overwrite it; the input file "
                    "can never be overwritten)")

    size_bytes = input_path.stat().st_size
    if size_bytes == 0:
        raise FixError("input file is empty")
    if size_bytes > profile.max_file_size_mb * 1024 * 1024:
        raise FixError(
            f"input is {size_bytes / 1048576:.1f} MiB, above the "
            f"configured limit of {profile.max_file_size_mb:g} MiB; "
            "raise --max-file-size-mb if this file is trusted")
    with input_path.open("rb") as handle:
        header = handle.read(1024)
    if header.find(b"%PDF-") == -1:
        raise FixError("input does not start with a PDF header (%PDF-); "
                       "it is not a PDF document")
    input_hash_before = _sha256(input_path)

    try:
        from pypdf import PdfReader, PdfWriter
        from pypdf.errors import PdfReadError
        from pypdf.generic import (ArrayObject, DictionaryObject,
                                   FloatObject, NameObject)
    except ImportError as exc:  # pragma: no cover
        raise FixError("the pypdf library is not installed") from exc

    try:
        reader = PdfReader(str(input_path), strict=False)
    except Exception as exc:
        raise FixError("PDF structure could not be parsed; the file "
                       "appears corrupt or truncated") from exc
    encrypted = bool(reader.is_encrypted)
    if encrypted:
        unlocked = False
        for candidate in (password, ""):
            if candidate is None:
                continue
            try:
                if int(reader.decrypt(candidate)) != 0:
                    unlocked = True
                    break
            except Exception:
                continue
        if not unlocked:
            raise FixError(
                "PDF is encrypted and could not be opened with an "
                "empty password"
                + (" or the supplied password." if password else
                   ". Supply a password via the PRINTGUARD_PDF_PASSWORD "
                   "environment variable (never as a CLI argument)."))
        warnings.append(
            "input PDF is encrypted; the fixed copy is written "
            "UNENCRYPTED (password and permission restrictions are "
            "not carried over)")

    try:
        page_count = len(reader.pages)
    except Exception as exc:
        raise FixError("PDF page tree could not be read; the file "
                       "appears corrupt") from exc
    if not page_count:
        raise FixError("PDF contains no pages")
    if page_count > profile.max_pages:
        raise FixError(
            f"PDF has {page_count} pages, above the configured limit "
            f"of {profile.max_pages}; raise --max-pages if this file "
            "is trusted (fix never silently processes only some pages)")
    try:
        pages = list(reader.pages)
    except Exception as exc:
        raise FixError("PDF page tree could not be read; the file "
                       "appears corrupt") from exc

    mode = fix_mode(profile)
    trim_w, trim_h, trim_source = _effective_trim(profile)
    if not options.no_boxes and trim_w is None:
        raise FixError(
            f"profile '{profile.name}' has no trim size; pass "
            "--trim WxH for the box fix, or --no-boxes for a "
            "metadata-only fix")
    if options.no_boxes and options.keep_cropbox:
        warnings.append("--keep-cropbox has no effect with --no-boxes")
    if mode == "cover-all-sides" and not options.no_boxes \
            and trim_source == "full_cover_trim_box_size":
        warnings.append(
            "cover profile without a computed spine: --trim is taken "
            "as the full cover/spread trim-box size (including spine), "
            "not the single-book trim size")
    if profile.provider == "kdp-hardcover-cover" and not options.no_boxes:
        warnings.append(
            "kdp-hardcover-cover: exact cover size/wrap is not "
            "verified (no published KDP formula); boxes use the "
            "--trim size and profile bleed only")

    from .checker import _box_coords, _inherited_box

    page_plans: list[dict] = []
    for index, page in enumerate(pages):
        page_no = index + 1
        media = _inherited_box(page, "/MediaBox")
        crop = _inherited_box(page, "/CropBox")
        old = {
            "media_box_pt": _round_box(media),
            "crop_box_pt": _round_box(crop),
            "trim_box_pt": _round_box(_box_coords(page, "/TrimBox")),
            "bleed_box_pt": _round_box(_box_coords(page, "/BleedBox")),
            "art_box_pt": _round_box(_box_coords(page, "/ArtBox")),
        }
        try:
            rotation = int(page.get("/Rotate", 0) or 0) % 360
        except Exception:
            rotation = 0
        try:
            user_unit = float(page.get("/UserUnit", 1.0) or 1.0)
            if not math.isfinite(user_unit) or user_unit <= 0:
                user_unit = 1.0
        except Exception:
            user_unit = 1.0
        plan: dict[str, Any] = {
            "page": page_no, "rotation": rotation,
            "user_unit": user_unit, "old": old, "new": None,
            "changes": [], "warnings": [],
        }
        if not options.no_boxes:
            if media is None:
                raise FixError(
                    f"page {page_no} has no MediaBox; its size cannot "
                    "be determined, so box geometry cannot be fixed "
                    "(use --no-boxes for a metadata-only fix)")
            geometry = plan_page_boxes(
                media=media, crop=crop, trim_width_in=trim_w,
                trim_height_in=trim_h, bleed_in=profile.bleed_in,
                mode=mode, page_no=page_no, rtl=profile.rtl,
                rotation=rotation, user_unit=user_unit,
                tolerance_in=profile.tolerance_in)
            new_crop = crop if options.keep_cropbox \
                else geometry["bleed_box"]
            new = {
                "media_box_pt": old["media_box_pt"],
                "crop_box_pt": _round_box(new_crop),
                "trim_box_pt": _round_box(geometry["trim_box"]),
                "bleed_box_pt": _round_box(geometry["bleed_box"]),
                "art_box_pt": old["art_box_pt"],
            }
            plan["new"] = new
            plan["extent_box_pt"] = _round_box(geometry["extent_box"])
            plan["gutter_edge"] = geometry["gutter_edge"]
            plan["bleed_edges"] = geometry["bleed_edges"]
            plan["warnings"] = geometry["warnings"]
            for label, key in (("TrimBox", "trim_box_pt"),
                               ("BleedBox", "bleed_box_pt"),
                               ("CropBox", "crop_box_pt")):
                if label == "CropBox" and options.keep_cropbox:
                    continue
                if old[key] != new[key]:
                    plan["changes"].append(
                        f"{label} {_fmt_box(old[key])} -> "
                        f"{_fmt_box(new[key])}")
            if options.keep_cropbox and crop is not None:
                # A kept CropBox smaller than the BleedBox clips the
                # bleed area in viewers/printers and in re-checks.
                bleed_box = geometry["bleed_box"]
                if (crop[0] > bleed_box[0] + 0.5
                        or crop[1] > bleed_box[1] + 0.5
                        or crop[2] < bleed_box[2] - 0.5
                        or crop[3] < bleed_box[3] - 0.5):
                    plan["warnings"].append(
                        f"page {page_no}: kept CropBox is smaller "
                        "than the new BleedBox, so part of the bleed "
                        "area stays cropped away")
        page_plans.append(plan)

    try:
        before_metadata = {str(k): str(v) for k, v in
                           dict(reader.metadata or {}).items()}
    except Exception:
        before_metadata = {}
    try:
        xmp_present = reader.trailer["/Root"].get("/Metadata") is not None
    except Exception:
        xmp_present = False
    metadata = _metadata_plan(before_metadata, xmp_present, options)
    warnings.extend(metadata["warnings"])
    if (profile.provider or "").startswith("kdp") \
            and not options.strip_metadata \
            and any(k in metadata["after"]
                    for k in ("/Title", "/Author")):
        warnings.append(
            "KDP asks for no metadata in submitted files; consider "
            "--strip-metadata for the upload copy")
    for plan in page_plans:
        warnings.extend(plan["warnings"])

    warnings.append(
        "output is rewritten with pypdf (clone): content streams, "
        "fonts and images are copied without intentional change, but "
        "PDF structure, object numbering and compression may change; "
        "proof the fixed copy before publishing")

    before_recheck = _recheck_summary(
        check_pdf(input_path, profile, password=password))

    report: dict[str, Any] = {
        "tool": "creacrafkit-printguard",
        "version": __version__,
        "command": "fix",
        "dry_run": options.dry_run,
        "input": {"file": input_path.name, "size_bytes": size_bytes,
                  "sha256": input_hash_before, "encrypted": encrypted,
                  "page_count": len(pages)},
        "output": {"file": output_path.name if output_path else None,
                   "written": False, "size_bytes": None,
                   "sha256": None, "encrypted": False},
        "profile": profile.name,
        "provider": profile.provider,
        "mode": None if options.no_boxes else mode,
        "trim_in": (None if options.no_boxes or trim_w is None else
                    {"width": round(trim_w, 4),
                     "height": round(trim_h, 4),
                     "source": trim_source}),
        "bleed_in": profile.bleed_in,
        "rtl": profile.rtl,
        "keep_cropbox": options.keep_cropbox,
        "pages": page_plans,
        "metadata": metadata,
        "warnings": warnings,
        "recheck": {"before": before_recheck, "after": None,
                    "box_issues_before":
                        before_recheck["box_issues_total"],
                    "box_issues_after": None,
                    "box_issues_improved": None},
        "input_unchanged": None,
    }
    if options.dry_run:
        report["input_unchanged"] = _sha256(input_path) \
            == input_hash_before
        return report

    # --- write to a temp file in the output directory, verify, rename
    assert output_path is not None
    try:
        writer = PdfWriter(clone_from=reader)
    except Exception as exc:
        raise FixError(f"could not clone the PDF for fixing: {exc}") \
            from exc
    if not options.no_boxes:
        if len(writer.pages) != len(page_plans):
            raise FixError("cloned page count differs from the input; "
                           "refusing to write")
        for writer_page, plan in zip(writer.pages, page_plans):
            for key, name in (("trim_box_pt", "/TrimBox"),
                              ("bleed_box_pt", "/BleedBox"),
                              ("crop_box_pt", "/CropBox")):
                if name == "/CropBox" and options.keep_cropbox:
                    continue
                values = plan["new"][key]
                writer_page[NameObject(name)] = ArrayObject(
                    [FloatObject(v) for v in values])
    if options.strip_metadata:
        if getattr(writer, "_info", None) is not None:
            info = writer._info.get_object()
            for key in list(info.keys()):
                del info[key]
        else:
            writer._info = writer._add_object(DictionaryObject())
        writer._root_object.pop(NameObject("/Metadata"), None)
    else:
        to_set = {}
        to_remove = []
        for attr, key in _METADATA_FIELDS:
            value = getattr(options, attr)
            if value is None and attr == "creator":
                value = CREATOR_STRING
            if value is None:
                continue
            if value == "":
                to_remove.append(key)
            else:
                to_set[key] = value
        if to_set:
            writer.add_metadata(to_set)
        if to_remove and getattr(writer, "_info", None) is not None:
            info = writer._info.get_object()
            for key in to_remove:
                info.pop(NameObject(key), None)
        if getattr(writer, "_info", None) is None:
            # An explicit empty info dict stops pypdf from injecting
            # its own /Producer into a metadata-free document.
            writer._info = writer._add_object(DictionaryObject())

    tmp_fd, tmp_name = tempfile.mkstemp(
        dir=str(output_path.parent), prefix=".printguard-fix-",
        suffix=".pdf")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(tmp_fd, "wb") as handle:
            writer.write(handle)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            # Keep the input's permission bits, but always leave the
            # new copy owner-writable (a read-only input should not
            # produce a read-only fixed copy).
            os.chmod(tmp_path,
                     stat.S_IMODE(input_path.stat().st_mode) | 0o200)
        except OSError:
            pass
        # Verify the temp file before it becomes the output: it must
        # re-open, keep the page count, carry the planned boxes and
        # metadata, and re-check without fatal structural errors.
        try:
            verify = PdfReader(str(tmp_path), strict=False)
            verify_count = len(verify.pages)
        except Exception as exc:
            raise FixError("written copy could not be re-opened; "
                           "no output was produced") from exc
        if verify.is_encrypted:
            raise FixError("written copy is unexpectedly encrypted; "
                           "no output was produced")
        if verify_count != len(pages):
            raise FixError("written copy has a different page count; "
                           "no output was produced")
        if not options.no_boxes:
            for verify_page, plan in zip(verify.pages, page_plans):
                for key, name in (("trim_box_pt", "/TrimBox"),
                                  ("bleed_box_pt", "/BleedBox")):
                    actual = _round_box(_box_coords(verify_page, name))
                    if actual != plan["new"][key]:
                        raise FixError(
                            f"page {plan['page']}: written {name} "
                            f"{_fmt_box(actual)} does not match the "
                            f"planned {_fmt_box(plan['new'][key])}; "
                            "no output was produced")
                if not options.keep_cropbox:
                    actual = _round_box(
                        _inherited_box(verify_page, "/CropBox"))
                    if actual != plan["new"]["crop_box_pt"]:
                        raise FixError(
                            f"page {plan['page']}: written CropBox "
                            "does not match the planned BleedBox; "
                            "no output was produced")
        try:
            actual_metadata = {str(k): str(v) for k, v in
                               dict(verify.metadata or {}).items()}
        except Exception:
            actual_metadata = {}
        # Dates and other untouched entries are already in the plan's
        # "after"; anything extra/missing is a writer surprise.
        if actual_metadata != metadata["after"]:
            warnings.append(
                "written metadata differs from the plan "
                f"(planned keys {sorted(metadata['after'])}, written "
                f"keys {sorted(actual_metadata)}); inspect the output")
            metadata["after"] = actual_metadata
        try:
            actual_xmp = verify.trailer["/Root"].get("/Metadata") \
                is not None
        except Exception:
            actual_xmp = False
        metadata["xmp_present_after"] = actual_xmp

        after_report = check_pdf(tmp_path, profile)
        after_recheck = _recheck_summary(after_report)
        fatal = [i.code for i in after_report.issues
                 if i.code in _FATAL_RECHECK_CODES]
        if fatal:
            raise FixError(
                "written copy failed structural re-check "
                f"({', '.join(sorted(set(fatal)))}); "
                "no output was produced")
        # Final safety re-check immediately before the rename: the
        # output must still not be the input, and an existing output
        # still needs --force.
        if _same_file(output_path, input_path):
            raise FixError("output resolves to the input file; "
                           "refusing to overwrite the input")
        for protected in protected_paths:
            if _same_file(output_path, Path(protected)):
                raise FixError("output resolves to a protected file")
        if _sha256(input_path) != input_hash_before:
            raise FixError("input changed during processing; no output published")
        from .output_safety import publish_temp
        try:
            publish_temp(tmp_path, output_path, replace=options.force)
        except FileExistsError as exc:
            raise FixError("output already exists; no output replaced") from exc
        except OSError as exc:
            raise FixError("could not safely publish output: "
                           f"{exc.strerror or type(exc).__name__}") from exc
        try:
            tmp_path.unlink()
        except OSError:
            pass
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise

    report["output"].update({
        "written": True,
        "size_bytes": output_path.stat().st_size,
        "sha256": _sha256(output_path),
    })
    report["recheck"]["after"] = after_recheck
    report["recheck"]["box_issues_after"] = \
        after_recheck["box_issues_total"]
    report["recheck"]["box_issues_improved"] = (
        after_recheck["box_issues_total"]
        < before_recheck["box_issues_total"])
    report["input_unchanged"] = _sha256(input_path) == input_hash_before
    if not report["input_unchanged"]:
        warnings.append(
            "input file hash changed during the fix (another process "
            "modified it?); PrintGuard never writes to the input")
    return report


def render_fix_json(report: dict) -> str:
    return json.dumps(report, indent=2, ensure_ascii=False) + "\n"


def render_fix_text(report: dict) -> str:
    lines: list[str] = []
    action = "Dry run (no file written)" if report["dry_run"] \
        else "Fixed copy written"
    lines.append(f"CreaCrafKit PrintGuard {report['version']} — fix")
    lines.append(
        f"{action}: {report['input']['file']} -> "
        f"{report['output']['file'] or '(no output)'}")
    trim = report["trim_in"]
    trim_text = (f"{trim['width']:g} x {trim['height']:g} in "
                 f"({trim['source']})" if trim else "none (--no-boxes)")
    lines.append(
        f"profile: {report['profile']} | mode: {report['mode']} | "
        f"trim: {trim_text} | bleed: {report['bleed_in']:g} in | "
        f"rtl: {report['rtl']} | pages: {report['input']['page_count']}")
    if report["input"]["encrypted"]:
        lines.append("input: encrypted (opened with supplied/empty "
                     "password); output: UNENCRYPTED")
    pages = report["pages"]
    for plan in pages[:50]:
        if plan["changes"]:
            lines.append(f"page {plan['page']}: "
                         + "; ".join(plan["changes"]))
        elif report["mode"] is not None:
            lines.append(f"page {plan['page']}: boxes already match "
                         "the planned geometry")
    if len(pages) > 50:
        lines.append(f"... and {len(pages) - 50} more page(s) "
                     "(use --format json for every page)")
    metadata = report["metadata"]
    lines.append("metadata: " + ("; ".join(metadata["changes"])
                                  if metadata["changes"]
                                  else "unchanged"))
    recheck = report["recheck"]
    before = recheck["before"]
    lines.append(
        f"re-check before: {before['issue_counts']['error']} error(s), "
        f"{before['issue_counts']['warning']} warning(s), "
        f"box issues: {recheck['box_issues_before']} "
        f"{ {k: v for k, v in before['box_issue_counts'].items() if v} }")
    if recheck["after"] is not None:
        after = recheck["after"]
        lines.append(
            f"re-check after: {after['issue_counts']['error']} "
            f"error(s), {after['issue_counts']['warning']} warning(s), "
            f"box issues: {recheck['box_issues_after']} "
            f"{ {k: v for k, v in after['box_issue_counts'].items() if v} }")
    else:
        lines.append("re-check after: not run (dry run)")
    for warning in report["warnings"]:
        lines.append(f"WARNING: {warning}")
    lines.append(
        "Note: boxes/metadata only; content was not intentionally "
        "changed. Proof the fixed copy and use the provider's own "
        "previewer before publishing.")
    return "\n".join(lines) + "\n"
