"""Core PDF preflight checks.

PrintGuard only *parses* a PDF with pypdf. It never executes JavaScript,
embedded actions, or any other active content, and it never sends the file
anywhere: everything runs locally.

Honesty notes (also in docs/limitations.md):
- Font embedding is "confirmed" only when a FontDescriptor with an embedded
  font file stream is actually inspected; otherwise the verdict is reported
  with lower certainty instead of being guessed.
- Effective image DPI is computed only when an image placement (a ``Do``
  operator under a known transformation matrix) is found in a content
  stream. Images that are never placed, or placed through constructs we do
  not model, report ``effective_dpi: null`` rather than a fabricated value.
- Content geometry (geometry.py) measures text/image/path bounding boxes
  against trim, safe margin and gutter. Text width is approximate when
  font widths are unavailable and clipping paths are not modelled, so
  margin findings are warnings; only text crossing the trim edge is an
  error. KDP margin numbers are verified rules (see kdp.py); for other
  profiles the defaults are labelled heuristic.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from . import color_checks as color_mod
from . import document_features as document_mod
from . import geometry as geometry_mod
from . import page_checks as page_checks_mod
from . import rtl_checks as rtl_mod
from .profiles import Profile

POINTS_PER_INCH = 72.0
MM_PER_INCH = 25.4

# The PDF "standard 14" fonts are not required to be embedded by the spec,
# although many print providers still ask for embedding.
STANDARD_14 = {
    "Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique",
    "Helvetica", "Helvetica-Bold", "Helvetica-Oblique",
    "Helvetica-BoldOblique", "Times-Roman", "Times-Bold", "Times-Italic",
    "Times-BoldItalic", "Symbol", "ZapfDingbats",
}

# Cooperative resource budgets for untrusted files. Depth limits alone do
# not bound work: a Form XObject tree can branch exponentially within the
# depth cap, and a small content stream can place an image 200,000 times.
# When a budget is exhausted the report says so (resource_limit_reached)
# instead of silently presenting a partial inventory as complete.
MAX_CONTENT_OPERATIONS = 5_000_000
MAX_FORM_VISITS = 100_000
MAX_IMAGE_ENTRIES = 50_000
MAX_FONT_ENTRIES = 10_000

# Providers whose interior bleed is on three edges only (top, bottom,
# outside; none on the bind/gutter side) -- KDP paperback/hardcover
# and IngramSpark, all verified 2027-01-01 (see kdp.py /
# ingramspark.py). Cover providers are not in this set.
INTERIOR_3EDGE_PROVIDERS = ("kdp-interior", "kdp-hardcover",
                            "ingramspark")
KDP_INTERIOR_PROVIDERS = ("kdp-interior", "kdp-hardcover")

BOX_KEYS = {
    "media": "/MediaBox",
    "crop": "/CropBox",
    "trim": "/TrimBox",
    "bleed": "/BleedBox",
    "art": "/ArtBox",
}


@dataclass
class Issue:
    code: str
    severity: str  # "error" | "warning" | "info"
    message: str
    page: Optional[int] = None  # 1-based page number, when applicable
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "page": self.page,
            "details": self.details,
        }


@dataclass
class FileReport:
    file: str  # base name only; full paths are not leaked into reports
    size_bytes: Optional[int] = None
    pdf_version: Optional[str] = None
    encrypted: bool = False
    page_count: Optional[int] = None
    pages: list[dict[str, Any]] = field(default_factory=list)
    page_checks: dict[str, Any] = field(
        default_factory=lambda: {"enabled": False})
    color: dict[str, Any] = field(
        default_factory=lambda: {"enabled": False})
    rtl: dict[str, Any] = field(
        default_factory=lambda: {"enabled": False})
    fonts: list[dict[str, Any]] = field(default_factory=list)
    images: list[dict[str, Any]] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    @property
    def status(self) -> str:
        if any(i.severity == "error" for i in self.issues):
            return "fail"
        if any(i.severity == "warning" for i in self.issues):
            return "warn"
        return "pass"

    def counts(self) -> dict[str, int]:
        result = {"error": 0, "warning": 0, "info": 0}
        for issue in self.issues:
            result[issue.severity] = result.get(issue.severity, 0) + 1
        return result

    def add(self, code: str, severity: str, message: str,
            page: Optional[int] = None,
            details: Optional[dict[str, Any]] = None) -> None:
        self.issues.append(Issue(code, severity, message, page, details or {}))

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "status": self.status,
            "size_bytes": self.size_bytes,
            "pdf_version": self.pdf_version,
            "encrypted": self.encrypted,
            "page_count": self.page_count,
            "pages": self.pages,
            "page_checks": self.page_checks,
            "color": self.color,
            "rtl": self.rtl,
            "fonts": self.fonts,
            "images": self.images,
            "issue_counts": self.counts(),
            "issues": [i.to_dict() for i in self.issues],
        }


def _round(value: float, digits: int = 3) -> float:
    return round(float(value), digits)


def _size_dict(width_pt: float, height_pt: float) -> dict[str, Any]:
    return {
        "width_pt": _round(width_pt, 2),
        "height_pt": _round(height_pt, 2),
        "width_in": _round(width_pt / POINTS_PER_INCH, 4),
        "height_in": _round(height_pt / POINTS_PER_INCH, 4),
        "width_mm": _round(width_pt / POINTS_PER_INCH * MM_PER_INCH, 2),
        "height_mm": _round(height_pt / POINTS_PER_INCH * MM_PER_INCH, 2),
    }


def _box_coords(page: Any, key: str) -> Optional[tuple[float, float, float, float]]:
    """Return raw box coordinates, or None if the box is not defined.

    We read the raw dictionary entry instead of pypdf's convenience
    properties, because those silently fall back to other boxes and would
    hide a missing TrimBox/BleedBox.
    """
    try:
        raw = page.get(key)
        if raw is None:
            return None
        values = [float(v) for v in raw.get_object()]
        if len(values) != 4 or not all(math.isfinite(v) for v in values):
            return None
        # Some producers write corners in reverse order; normalize so
        # size and margin arithmetic below see lower-left/upper-right.
        return (min(values[0], values[2]), min(values[1], values[3]),
                max(values[0], values[2]), max(values[1], values[3]))
    except Exception:
        return None


def _inherited_box(page: Any, key: str) -> Optional[tuple[float, float, float, float]]:
    """Box lookup that follows /Parent inheritance (for MediaBox/CropBox)."""
    node: Any = page
    seen = 0
    while node is not None and seen < 32:
        coords = _box_coords(node, key)
        if coords is not None:
            return coords
        try:
            parent = node.get("/Parent")
            node = parent.get_object() if parent is not None else None
        except Exception:
            return None
        seen += 1
    return None


# --------------------------------------------------------------------------
# Fonts
# --------------------------------------------------------------------------

def _font_embedded(font_dict: Any, clean_name: str = "",
                   depth: int = 0) -> tuple[Optional[bool], str]:
    """Return (embedded, certainty).

    embedded is True/False when a FontDescriptor could be inspected, and
    None when the structure does not allow a definite answer.
    """
    if depth > 8:  # cyclic DescendantFonts must not recurse forever
        return None, "heuristic"
    try:
        if str(font_dict.get("/Subtype", "")) == "/Type3":
            # Type3 glyphs are content streams inside the file itself;
            # there is no external font program to embed.
            return True, "confirmed"
        descriptor = font_dict.get("/FontDescriptor")
        if descriptor is not None:
            descriptor = descriptor.get_object()
            for key in ("/FontFile", "/FontFile2", "/FontFile3"):
                font_file = descriptor.get(key)
                if font_file is None:
                    continue
                # A key pointing at a PDF null object is not a font file.
                if type(font_file.get_object()).__name__ != "NullObject":
                    return True, "confirmed"
            return False, "confirmed"
        descendants = font_dict.get("/DescendantFonts")
        if descendants:
            results = [_font_embedded(d.get_object(), depth=depth + 1)
                       for d in descendants]
            if results and all(r[0] is True for r in results):
                return True, "confirmed"
            if results and all(r[0] is False for r in results):
                return False, "confirmed"
            return None, "heuristic"
    except Exception:
        return None, "heuristic"
    if clean_name in STANDARD_14:
        # Standard-14 fonts are resident in PDF readers; with no
        # FontDescriptor there is no embedded font program.
        return False, "heuristic"
    return None, "heuristic"


def _collect_fonts(resources: Any, page_no: int,
                   out: dict[Any, dict[str, Any]],
                   visited: set[int], depth: int = 0,
                   budget: Optional[dict[str, Any]] = None) -> None:
    if resources is None or depth > 8:
        return
    try:
        resources = resources.get_object()
        fonts = resources.get("/Font")
        if fonts is not None:
            for _name, ref in fonts.get_object().items():
                try:
                    font = ref.get_object()
                except Exception:
                    continue
                # Type3 fonts carry /Name instead of /BaseFont.
                base = str(font.get("/BaseFont")
                           or font.get("/Name") or "unknown").lstrip("/")
                # Subset fonts look like "ABCDEF+FontName".
                subset = "+" in base
                clean = base.split("+", 1)[-1]
                embedded, certainty = _font_embedded(font, clean)
                subtype = str(font.get("/Subtype", "")).lstrip("/") or None
                # The same font name can appear embedded on one page and
                # not embedded on another; merging by name alone would
                # hide the non-embedded copy, so key by verdict too.
                key = (base, subtype, embedded, certainty)
                if key not in out and len(out) >= MAX_FONT_ENTRIES:
                    if budget is not None:
                        budget["exceeded"] = True
                    continue
                entry = out.setdefault(key, {
                    "name": base,
                    "clean_name": clean,
                    "subtype": subtype,
                    "subset": subset,
                    "embedded": embedded,
                    "embedding_certainty": certainty,
                    "standard_14": clean in STANDARD_14,
                    "pages": [],
                })
                if page_no not in entry["pages"]:
                    entry["pages"].append(page_no)
        xobjects = resources.get("/XObject")
        if xobjects is not None:
            for _name, ref in xobjects.get_object().items():
                try:
                    obj = ref.get_object()
                    if str(obj.get("/Subtype", "")) == "/Form":
                        marker = id(obj)
                        if marker in visited:
                            continue
                        visited.add(marker)
                        _collect_fonts(obj.get("/Resources"), page_no, out,
                                       visited, depth + 1, budget)
                except Exception:
                    continue
    except Exception:
        return


# --------------------------------------------------------------------------
# Images and effective DPI
# --------------------------------------------------------------------------

# A transformation matrix is (a, b, c, d, e, f):
#   x' = a*x + c*y + e ; y' = b*x + d*y + f
Matrix = tuple[float, float, float, float, float, float]
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _multiply(m1: Matrix, m2: Matrix) -> Matrix:
    """Return m1 applied after m2 (PDF cm concatenation order)."""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + b1 * c2,
        a1 * b2 + b1 * d2,
        c1 * a2 + d1 * c2,
        c1 * b2 + d1 * d2,
        e1 * a2 + f1 * c2 + e2,
        e1 * b2 + f1 * d2 + f2,
    )


def _color_space_name(value: Any) -> Optional[str]:
    """Normalize a ColorSpace entry to a name like '/DeviceRGB'.

    Array colour spaces (ICCBased, Separation, ...) report their family
    name only; stringifying the raw array would leak object reprs,
    including memory addresses, into reports.
    """
    try:
        if value is None:
            return None
        resolved = value.get_object() if hasattr(value, "get_object") else value
        if isinstance(resolved, (list, tuple)):
            if not resolved:
                return None
            resolved = resolved[0]
            resolved = (resolved.get_object()
                        if hasattr(resolved, "get_object") else resolved)
        text = str(resolved)
        return text if text.startswith("/") else None
    except Exception:
        return None


def _image_entry(obj: Any, page_no: int) -> Optional[dict[str, Any]]:
    try:
        width = int(obj.get("/Width"))
        height = int(obj.get("/Height"))
    except Exception:
        return None
    try:
        bits = (int(obj["/BitsPerComponent"])
                if obj.get("/BitsPerComponent") is not None else None)
    except Exception:
        bits = None
    valid_dimensions = width > 0 and height > 0
    return {
        "page": page_no,
        "width_px": width,
        "height_px": height,
        "bits_per_component": bits,
        "color_space": _color_space_name(obj.get("/ColorSpace")),
        "display_width_in": None,
        "display_height_in": None,
        "effective_dpi_x": None,
        "effective_dpi_y": None,
        "effective_dpi": None,
        "dpi_certainty": ("not_placed_or_not_modelled" if valid_dimensions
                          else "invalid_dimensions"),
    }


def _walk_content(page: Any, resources: Any, page_no: int,
                  images: list[dict[str, Any]],
                  image_objects: dict[int, dict[str, Any]],
                  ctm: Matrix = IDENTITY, depth: int = 0,
                  budget: Optional[dict[str, Any]] = None,
                  user_unit: float = 1.0) -> None:
    """Find image placements and compute honest effective DPI from the CTM."""
    if depth > 8:
        return
    try:
        from pypdf.generic import ContentStream

        if hasattr(page, "get_contents"):
            stream = page.get_contents()
            if stream is None:
                return
            content = ContentStream(stream, getattr(page, "pdf", None))
        else:
            # A Form XObject is itself a content stream.
            content = ContentStream(page, None)
        operations = content.operations
    except Exception:
        return
    try:
        resources = resources.get_object() if resources is not None else None
        xobjects = resources.get("/XObject") if resources is not None else None
        xobjects = xobjects.get_object() if xobjects is not None else {}
    except Exception:
        xobjects = {}

    stack: list[Matrix] = []
    current = ctm
    for operands, operator in operations:
        if budget is not None:
            budget["operations"] += 1
            if budget["operations"] > MAX_CONTENT_OPERATIONS:
                budget["exceeded"] = True
                return
        op = operator.decode("latin-1") if isinstance(operator, bytes) else str(operator)
        try:
            if op == "q":
                stack.append(current)
            elif op == "Q":
                if stack:
                    current = stack.pop()
            elif op == "cm" and len(operands) == 6:
                matrix = tuple(float(v) for v in operands)  # type: ignore[assignment]
                current = _multiply(matrix, current)  # type: ignore[arg-type]
            elif op == "Do" and operands:
                name = str(operands[0])
                ref = xobjects.get(name)
                if ref is None:
                    continue
                obj = ref.get_object()
                subtype = str(obj.get("/Subtype", ""))
                if subtype == "/Image":
                    entry = _image_entry(obj, page_no)
                    if entry is None:
                        continue
                    # An image XObject paints the unit square transformed
                    # by the CTM: width vector (a, b), height vector (c, d).
                    if (budget is not None
                            and budget["images"] >= MAX_IMAGE_ENTRIES):
                        budget["exceeded"] = True
                        continue
                    # /UserUnit scales the default user space, so it
                    # scales the physical display size (and thus DPI).
                    a, b, c, d, _e, _f = current
                    disp_w_pt = math.hypot(a, b) * user_unit
                    disp_h_pt = math.hypot(c, d) * user_unit
                    if (disp_w_pt > 0 and disp_h_pt > 0
                            and entry["width_px"] > 0
                            and entry["height_px"] > 0):
                        entry["display_width_in"] = _round(disp_w_pt / 72.0, 4)
                        entry["display_height_in"] = _round(disp_h_pt / 72.0, 4)
                        entry["effective_dpi_x"] = _round(
                            entry["width_px"] / (disp_w_pt / 72.0), 1)
                        entry["effective_dpi_y"] = _round(
                            entry["height_px"] / (disp_h_pt / 72.0), 1)
                        entry["effective_dpi"] = min(
                            entry["effective_dpi_x"], entry["effective_dpi_y"])
                        entry["dpi_certainty"] = "computed_from_placement_matrix"
                    images.append(entry)
                    image_objects[id(obj)] = entry
                    if budget is not None:
                        budget["images"] += 1
                elif subtype == "/Form":
                    if budget is not None:
                        budget["forms"] += 1
                        if budget["forms"] > MAX_FORM_VISITS:
                            budget["exceeded"] = True
                            continue
                    form_matrix = obj.get("/Matrix")
                    inner = current
                    if form_matrix is not None and len(form_matrix) == 6:
                        inner = _multiply(
                            tuple(float(v) for v in form_matrix), current)  # type: ignore[arg-type]
                    _walk_content(obj, obj.get("/Resources") or resources,
                                  page_no, images, image_objects, inner,
                                  depth + 1, budget, user_unit)
        except Exception:
            continue


def _collect_unplaced_images(resources: Any, page_no: int,
                             placed_ids: set[int],
                             images: list[dict[str, Any]],
                             visited: set[int], depth: int = 0,
                             budget: Optional[dict[str, Any]] = None) -> None:
    """List image XObjects that exist but were never placed via Do."""
    if resources is None or depth > 8:
        return
    try:
        resources = resources.get_object()
        xobjects = resources.get("/XObject")
        if xobjects is None:
            return
        for _name, ref in xobjects.get_object().items():
            try:
                obj = ref.get_object()
                subtype = str(obj.get("/Subtype", ""))
                if subtype == "/Image" and id(obj) not in placed_ids:
                    if (budget is not None
                            and budget["images"] >= MAX_IMAGE_ENTRIES):
                        budget["exceeded"] = True
                        continue
                    entry = _image_entry(obj, page_no)
                    if entry is not None:
                        images.append(entry)
                        if budget is not None:
                            budget["images"] += 1
                elif subtype == "/Form" and id(obj) not in visited:
                    visited.add(id(obj))
                    _collect_unplaced_images(obj.get("/Resources"), page_no,
                                             placed_ids, images, visited,
                                             depth + 1, budget)
            except Exception:
                continue
    except Exception:
        return



# --------------------------------------------------------------------------
# Content geometry (v0.4.0)
# --------------------------------------------------------------------------

def _geometry_inputs(profile: Profile, page_no: int, page_count: int,
                     coords: dict, reference: tuple, size_source: str,
                     eff_w: float, eff_h: float, rotation: int,
                     user_unit: float, tolerance_pt: float) -> dict:
    """Resolve trim box, margins and rule basis for geometry measurement.

    Trim resolution order: explicit TrimBox; for KDP interiors a
    bleed-inclusive page (gutter edge flush, 0.125 in bleed on top,
    bottom and outside) with trim inferred from the page extent; a
    generic bleed page matching trim + bleed on all sides; otherwise
    the CropBox/MediaBox proxy already used for page size.
    """
    media = coords["media"]
    crop = coords["crop"]
    extent = media
    if crop is not None:
        extent = (max(media[0], crop[0]), max(media[1], crop[1]),
                  min(media[2], crop[2]), min(media[3], crop[3]))
    trim_box = reference
    trim_source = size_source
    bleed_pt = profile.bleed_in * POINTS_PER_INCH / user_unit
    # RTL books reverse pagination: odd pages are left-hand pages
    # (gutter right), even pages right-hand (gutter left). This also
    # flips which display edge is the bleed outside edge below.
    gutter_side = ("right" if page_no % 2 == 1 else "left") if profile.rtl \
        else ("left" if page_no % 2 == 1 else "right")
    outside_side = "right" if gutter_side == "left" else "left"

    if coords["trim"] is None and profile.bleed_in > 0:
        if profile.provider in INTERIOR_3EDGE_PROVIDERS:
            page_is_trim = (
                profile.trim_width_in is not None
                and abs(eff_w - profile.trim_width_in * 72) <= tolerance_pt
                and abs(eff_h - profile.trim_height_in * 72) <= tolerance_pt)
            if not page_is_trim:
                # Display gutter edge -> unrotated edge carrying no bleed.
                inverse = {v: k for k, v in
                           geometry_mod._EDGE_MAP[rotation % 360].items()}
                flush = inverse[gutter_side]
                x0, y0, x1, y1 = extent
                if flush != "left":
                    x0 += bleed_pt
                if flush != "right":
                    x1 -= bleed_pt
                if flush != "bottom":
                    y0 += bleed_pt
                if flush != "top":
                    y1 -= bleed_pt
                if x1 > x0 and y1 > y0:
                    trim_box = (x0, y0, x1, y1)
                    # Keep the v0.4.0 KDP label stable; other
                    # 3-edge providers get the generic label.
                    label = ("inferred_kdp_bleed"
                             if profile.provider in
                             KDP_INTERIOR_PROVIDERS
                             else "inferred_provider_bleed")
                    trim_source = (label
                                   if profile.trim_width_in is not None
                                   else label + "_assumed")
        elif profile.trim_width_in is not None:
            target_w = (profile.trim_width_in + 2 * profile.bleed_in) * 72
            target_h = (profile.trim_height_in + 2 * profile.bleed_in) * 72
            if (abs(eff_w - target_w) <= tolerance_pt
                    and abs(eff_h - target_h) <= tolerance_pt):
                trim_box = (extent[0] + bleed_pt, extent[1] + bleed_pt,
                            extent[2] - bleed_pt, extent[3] - bleed_pt)
                trim_source = "inferred_bleed"

    if profile.provider == "ingramspark":
        from .ingramspark import (INGRAM_INTERIOR_SOURCE_URL,
                                  INGRAM_SOURCE_CHECKED, MARGIN_IN)
        safe = profile.safe_margin_in
        if safe is None:
            safe = MARGIN_IN
        gutter = profile.gutter_margin_in
        if gutter is None:
            gutter = MARGIN_IN
        basis = ("ingramspark"
                 if safe == MARGIN_IN and gutter == MARGIN_IN
                 else "custom")
        source_url = INGRAM_INTERIOR_SOURCE_URL
        source_checked = INGRAM_SOURCE_CHECKED
        bleed_edges = ({"top", "bottom", outside_side}
                       if profile.bleed_in > 0 else set())
    elif profile.provider in KDP_INTERIOR_PROVIDERS:
        from .kdp import (KDP_SOURCE_CHECKED, KDP_SOURCE_URL,
                          gutter_margin_in, outside_margin_in)
        safe = profile.safe_margin_in
        if safe is None:
            safe = outside_margin_in(profile.bleed_in > 0)
        gutter = profile.gutter_margin_in
        if gutter is None:
            gutter = gutter_margin_in(page_count)
            if gutter is None:
                # Below KDP's 24-page minimum (already an error) or above
                # its 828-page table: use the nearest published band so
                # geometry is still measured, and say so in the report.
                gutter = 0.375 if page_count < 24 else 0.875
        basis = ("custom" if profile.safe_margin_in is not None
                 and profile.gutter_margin_in is not None else "kdp")
        source_url, source_checked = KDP_SOURCE_URL, KDP_SOURCE_CHECKED
        bleed_edges = ({"top", "bottom", outside_side}
                       if profile.bleed_in > 0 else set())
    else:
        safe = profile.safe_margin_in
        if safe is None:
            safe = 0.375 if profile.bleed_in > 0 else 0.25
        gutter = profile.gutter_margin_in
        if gutter is None:
            gutter = 0.375
        basis = ("custom" if profile.safe_margin_in is not None
                 and profile.gutter_margin_in is not None else "heuristic")
        source_url = source_checked = None
        bleed_edges = ({"left", "right", "top", "bottom"}
                       if profile.bleed_in > 0 else set())

    return {
        "trim_box": trim_box, "trim_source": trim_source,
        "extent_box": extent, "safe_margin_in": safe,
        "gutter_margin_in": gutter, "bleed_in": profile.bleed_in,
        "bleed_edges": bleed_edges, "rule_basis": basis,
        "source_url": source_url, "source_checked": source_checked,
        "rtl": profile.rtl,
    }

# --------------------------------------------------------------------------
# Main check
# --------------------------------------------------------------------------

def check_pdf(path: Path, profile: Profile,
              password: Optional[str] = None) -> FileReport:
    # Library callers get the same guarantees as CLI users: an invalid
    # profile (e.g. NaN limits) raises ProfileError instead of silently
    # disabling checks.
    profile.validate()
    report = FileReport(file=path.name)

    try:
        report.size_bytes = path.stat().st_size
    except OSError:
        report.add("unreadable_file", "error", "File cannot be read.")
        return report

    max_bytes = profile.max_file_size_mb * 1024 * 1024
    if report.size_bytes > max_bytes:
        report.add(
            "file_too_large", "error",
            f"File is {report.size_bytes / 1048576:.1f} MiB, above the "
            f"configured limit of {profile.max_file_size_mb:g} MiB; "
            "it was not parsed.",
            details={"size_bytes": report.size_bytes,
                     "limit_mb": profile.max_file_size_mb},
        )
        return report
    if report.size_bytes == 0:
        report.add("empty_file", "error", "File is empty.")
        return report

    try:
        with path.open("rb") as handle:
            header = handle.read(1024)
    except OSError:
        report.add("unreadable_file", "error", "File cannot be read.")
        return report

    marker = header.find(b"%PDF-")
    if marker == -1:
        report.add("not_a_pdf", "error",
                   "File does not start with a PDF header (%PDF-); "
                   "it is not a PDF document.")
        return report
    version = header[marker + 5:marker + 8].decode("latin-1", "replace").strip()
    report.pdf_version = version or None

    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError:  # pragma: no cover - dependency declared in pyproject
        report.add("missing_dependency", "error",
                   "The pypdf library is not installed.")
        return report

    try:
        reader = PdfReader(str(path), strict=False)
    except PdfReadError:
        report.add("corrupt_pdf", "error",
                   "PDF structure could not be parsed; the file appears "
                   "corrupt or truncated.")
        return report
    except Exception:
        report.add("corrupt_pdf", "error",
                   "PDF could not be opened; the file appears corrupt "
                   "or unsupported.")
        return report

    report.encrypted = bool(reader.is_encrypted)
    if report.encrypted:
        unlocked_with: Optional[str] = None  # "supplied" | "empty"
        for label, candidate in (("supplied", password), ("empty", "")):
            if candidate is None:
                continue
            try:
                if int(reader.decrypt(candidate)) != 0:
                    unlocked_with = label
                    break
            except Exception:
                continue
        if unlocked_with is None:
            report.add(
                "encrypted_pdf", "error",
                "PDF is encrypted and could not be opened with an empty "
                "password"
                + (" or the supplied password." if password else
                   ". Supply a password via the PRINTGUARD_PDF_PASSWORD "
                   "environment variable to inspect it."),
            )
            return report
        report.add(
            "encrypted_pdf_opened", "warning",
            "PDF is encrypted; it was opened "
            + ("with the supplied password."
               if unlocked_with == "supplied" else
               "with an empty password."),
        )

    try:
        report.page_count = len(reader.pages)
        # Do not construct a second, unbounded list of all page objects.
        # pypdf may still flatten its page tree internally when counting;
        # this is a cooperative limit, not a memory sandbox.
        pages = [reader.pages[i] for i in
                 range(min(report.page_count, profile.max_pages))]
    except Exception:
        report.add("corrupt_pdf", "error",
                   "PDF page tree could not be read; the file appears corrupt.")
        return report

    if report.page_count == 0:
        report.add("no_pages", "error", "PDF contains no pages.")
        return report
    if report.page_count > profile.max_pages:
        report.add(
            "too_many_pages", "error",
            f"PDF has {report.page_count} pages, above the configured "
            f"limit of {profile.max_pages}; only the first "
            f"{profile.max_pages} pages were inspected.",
            details={"page_count": report.page_count,
                     "limit": profile.max_pages},
        )

    feature_scan = document_mod.scan_document_features(reader, pages)
    for feature in feature_scan["features"]:
        code, severity, message = document_mod.FEATURE_FINDINGS[feature]
        report.add(code, severity, message)
    if not feature_scan["complete"]:
        report.add("pdf_feature_scan_incomplete", "warning",
                   "Selected PDF feature scan could not finish; absence of "
                   "a finding is not evidence of absence.",
                   details={"objects_visited": feature_scan["objects_visited"],
                            "object_budget": feature_scan["object_budget"]})

    # Provider page-count rules (KDP paperback min 24, hardcover
    # 75-550, IngramSpark min 18; even count where required).
    if profile.min_pages is not None and report.page_count < profile.min_pages:
        report.add("too_few_pages", "error",
                   f"PDF has {report.page_count} pages, below the "
                   f"profile minimum of {profile.min_pages} pages.",
                   details={"page_count": report.page_count,
                            "min_pages": profile.min_pages,
                            "source_url": profile.source_url,
                            "source_checked": profile.source_checked})
    if (profile.provider_max_pages is not None
            and report.page_count > profile.provider_max_pages):
        report.add("too_many_pages_provider", "error",
                   f"PDF has {report.page_count} pages, above the "
                   f"profile maximum of {profile.provider_max_pages} "
                   "pages.",
                   details={"page_count": report.page_count,
                            "provider_max_pages":
                                profile.provider_max_pages,
                            "source_url": profile.source_url,
                            "source_checked": profile.source_checked})
    if profile.provider == "kdp-interior":
        from .kdp import paperback_page_limits
        trim = ((profile.trim_width_in, profile.trim_height_in)
                if profile.trim_width_in is not None else None)
        minimum, maximum, verified = paperback_page_limits(profile.paper, trim)
        final = report.page_count + report.page_count % 2
        limits = {"paper": profile.paper, "min_pages": minimum,
                  "max_pages": maximum, "printed_page_count": final,
                  "trim_limits_verified": verified, "source_url": profile.source_url}
        if maximum is None:
            report.add("kdp_paperback_paper_unavailable", "error",
                       "Selected paper/ink option is unavailable for this KDP trim.",
                       details=limits)
        elif ((report.page_count < minimum and
               (profile.min_pages is None or report.page_count >= profile.min_pages))
              or final > maximum):
            report.add("kdp_paperback_page_limit", "error",
                       f"Selected KDP paperback paper/trim requires {minimum}-{maximum} "
                       "pages (including the final even print count).",
                       details=limits)
        if not verified and trim is not None:
            report.add("kdp_trim_limits_unverified", "info",
                       "This trim is not in the verified KDP US paperback table; "
                       "only global paper bounds were checked.", details=limits)
    elif profile.provider == "kdp-hardcover":
        from .kdp import HARDCOVER_TRIMS
        if profile.paper not in ("white", "cream", "premium-color"):
            report.add("kdp_hardcover_paper_unavailable", "error",
                       "Selected paper/ink option is unavailable for KDP hardcover.",
                       details={"paper": profile.paper, "source_url": profile.source_url})
        if profile.trim_width_in is not None:
            trim = (profile.trim_width_in, profile.trim_height_in)
            if not any(all(abs(a - b) <= 0.005 for a, b in zip(trim, size))
                       for size in HARDCOVER_TRIMS):
                report.add("kdp_hardcover_trim_unavailable", "error",
                           "Selected trim is not in the five published KDP hardcover sizes.",
                           details={"source_url": profile.source_url})

    if profile.require_even_pages and report.page_count % 2 == 1:
        if profile.provider == "ingramspark":
            odd_message = (
                f"PDF has an odd page count ({report.page_count}); "
                "IngramSpark requires the page count to be divisible "
                "by two and adds blank pages during processing "
                "(verified 2027-01-01).")
        else:
            odd_message = (
                f"PDF has an odd page count ({report.page_count}); "
                "KDP rounds the count up to an even number, adding a "
                "blank page at the end.")
        report.add("odd_page_count", "warning", odd_message,
                   details={"page_count": report.page_count,
                            "rounded_page_count": report.page_count + 1,
                            "source_url": profile.source_url,
                            "source_checked": profile.source_checked})
    if profile.provider == "ingramspark":
        report.add("ingramspark_margins", "info",
                   "IngramSpark recommends margins of at least 0.5 in "
                   "from final trim on all sides (including page "
                   "numbers and non-bleeding text/art), bleed 0.125 "
                   "in past trim except the bind/spine side, final "
                   "page blank, fonts embedded, PDF/X-1a:2001 "
                   "recommended (verified 2027-01-01). Maximum page "
                   "count depends on paper/binding and is not "
                   "checked. "
                   + ("Content position is measured per page "
                      "(content_geometry in the JSON report)."
                      if profile.content_geometry else
                      "Content position is not measured "
                      "(enable --content-geometry to measure it)."),
                   details={"margin_in": 0.5, "bleed_in": 0.125,
                            "source_url": profile.source_url,
                            "source_checked": profile.source_checked})
    if profile.provider in KDP_INTERIOR_PROVIDERS:
        from .kdp import gutter_margin_in, outside_margin_in
        gutter = gutter_margin_in(report.page_count)
        if gutter is not None:
            report.add("kdp_margins", "info",
                       f"KDP minimum margins for {report.page_count} pages: "
                       f"inside (gutter) {gutter:g} in, top/bottom/outside "
                       f"{outside_margin_in(profile.bleed_in > 0):g} in. "
                       + ("RTL pagination: odd pages are left-hand "
                          "(gutter on the right), even pages "
                          "right-hand (gutter on the left). "
                          if profile.rtl else "")
                       + ("Content position is measured per page "
                          "(content_geometry in the JSON report)."
                          if profile.content_geometry else
                          "Content position is not measured "
                          "(enable --content-geometry to measure it)."),
                       details={"gutter_margin_in": gutter,
                                "provider": profile.provider,
                                "rtl": profile.rtl,
                                "outside_margin_in": outside_margin_in(profile.bleed_in > 0),
                                "source_url": profile.source_url,
                                "source_checked": profile.source_checked})

    tolerance_pt = profile.tolerance_in * POINTS_PER_INCH
    page_sizes: list[tuple[float, float]] = []
    fonts: dict[Any, dict[str, Any]] = {}
    budget: dict[str, Any] = {"operations": 0, "forms": 0, "images": 0,
                              "exceeded": False}
    full_bleed_pages: list[int] = []
    page_checks_enabled = bool(
        profile.crop_mark_check or profile.blank_page_check
        or profile.white_border_check or profile.single_sided)
    color_inventory = color_mod.ColorInventory() \
        if profile.color_check else None
    color_elements: list = []
    page_check_details: list = []
    dimension_pages: list = []

    for index, page in enumerate(pages):
        page_no = index + 1
        boxes: dict[str, Any] = {}
        coords: dict[str, Optional[tuple[float, float, float, float]]] = {}
        for label, key in BOX_KEYS.items():
            found = (_inherited_box(page, key) if label in ("media", "crop")
                     else _box_coords(page, key))
            coords[label] = found
            if found is None:
                boxes[label] = None
            else:
                boxes[label] = {
                    "x0_pt": _round(found[0], 2), "y0_pt": _round(found[1], 2),
                    "x1_pt": _round(found[2], 2), "y1_pt": _round(found[3], 2),
                    **_size_dict(abs(found[2] - found[0]),
                                 abs(found[3] - found[1])),
                }

        media = coords["media"]
        if media is None:
            report.add("missing_mediabox", "error",
                       "Page has no MediaBox; its size cannot be determined.",
                       page=page_no)
            page_check_details.append(None)
            continue
        media_w, media_h = media[2] - media[0], media[3] - media[1]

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

        # Effective trim size: TrimBox when present; otherwise the PDF
        # default for TrimBox is the CropBox, and CropBox defaults to
        # MediaBox, so follow that chain instead of jumping to MediaBox.
        trim = coords["trim"]
        crop = coords["crop"]
        if trim is not None:
            reference = trim
            size_source = "trim_box"
        elif crop is not None:
            reference = crop
            size_source = "crop_box_proxy"
        else:
            reference = media
            size_source = "media_box_proxy"
        trim_w = (reference[2] - reference[0]) * user_unit
        trim_h = (reference[3] - reference[1]) * user_unit
        eff_w, eff_h = (trim_h, trim_w) if rotation in (90, 270) else (trim_w, trim_h)
        page_sizes.append((eff_w, eff_h))

        report.pages.append({
            "page": page_no,
            "rotation": rotation,
            "user_unit": user_unit,
            "size_source": size_source,
            "size": _size_dict(eff_w, eff_h),
            "boxes": boxes,
        })

        if eff_w <= 0 or eff_h <= 0:
            report.add("invalid_page_size", "error",
                       "Page size is zero or negative "
                       f"({eff_w / 72:g} x {eff_h / 72:g} in); the page "
                       "cannot be printed.", page=page_no)

        if coords["trim"] is None:
            report.add("missing_trimbox", "info",
                       "No TrimBox defined; page size is taken from the "
                       + ("CropBox." if crop is not None else "MediaBox."),
                       page=page_no)

        # KDP full-cover mode: profile trim is the single-book trim, while
        # the PDF page is the whole wraparound cover including bleed.
        # Comparing that page with the book trim (or measuring bleed from
        # the page extent itself) fails every correct cover, so the
        # generic trim/bleed checks below are skipped and the expected
        # full-cover size comparison after the page loop governs instead.
        kdp_full_cover = (profile.provider == "kdp-cover"
                          and profile.trim_width_in is not None
                          and profile.trim_height_in is not None
                          and profile.page_count is not None)

        if (not kdp_full_cover
                and profile.trim_width_in is not None
                and profile.trim_height_in is not None):
            target_w = profile.trim_width_in * POINTS_PER_INCH
            target_h = profile.trim_height_in * POINTS_PER_INCH
            bleed_page = False
            if (profile.provider in INTERIOR_3EDGE_PROVIDERS
                    and profile.bleed_in > 0):
                from .kdp import interior_page_size_in
                bw, bh = interior_page_size_in(profile.trim_width_in,
                                               profile.trim_height_in, True)
                bleed_page = (abs(eff_w - bw * 72) <= tolerance_pt
                              and abs(eff_h - bh * 72) <= tolerance_pt)
                if bleed_page and size_source != "trim_box":
                    report.pages[-1]["inferred_trim_in"] = {
                        "width_in": profile.trim_width_in,
                        "height_in": profile.trim_height_in,
                        "basis": "page size minus provider interior "
                                 "bleed (0.125 in width, 0.25 in "
                                 "height)"}
            if (not bleed_page
                    and (abs(eff_w - target_w) > tolerance_pt
                         or abs(eff_h - target_h) > tolerance_pt)):
                report.add(
                    "trim_size_mismatch", "error",
                    f"Page size {eff_w / 72:.3f} x {eff_h / 72:.3f} in does "
                    f"not match target trim {profile.trim_width_in:g} x "
                    f"{profile.trim_height_in:g} in within "
                    f"{profile.tolerance_in:g} in tolerance.",
                    page=page_no,
                    details={"width_in": _round(eff_w / 72, 4),
                             "height_in": _round(eff_h / 72, 4),
                             "target_width_in": profile.trim_width_in,
                             "target_height_in": profile.trim_height_in,
                             "tolerance_in": profile.tolerance_in},
                )

        if profile.bleed_in > 0 and not kdp_full_cover:
            bleed = coords["bleed"]
            if bleed is None:
                severity = "error" if profile.require_bleed_box else "warning"
                report.add(
                    "missing_bleedbox", severity,
                    f"No BleedBox defined, but profile '{profile.name}' "
                    f"expects {profile.bleed_in:g} in bleed.",
                    page=page_no,
                )
            else:
                # Bleed only exists where the page actually extends: a
                # BleedBox drawn beyond the MediaBox/CropBox does not
                # create printable bleed area, so cap margins at the
                # page extent.
                extent = media
                if crop is not None:
                    extent = (max(media[0], crop[0]), max(media[1], crop[1]),
                              min(media[2], crop[2]), min(media[3], crop[3]))
                margins_pt = {
                    "left": (reference[0]
                             - max(bleed[0], extent[0])) * user_unit,
                    "bottom": (reference[1]
                               - max(bleed[1], extent[1])) * user_unit,
                    "right": (min(bleed[2], extent[2])
                              - reference[2]) * user_unit,
                    "top": (min(bleed[3], extent[3])
                            - reference[3]) * user_unit,
                }
                required_pt = profile.bleed_in * POINTS_PER_INCH
                required_sides = dict(margins_pt)
                if profile.provider in INTERIOR_3EDGE_PROVIDERS:
                    # Interior bleed is on top/bottom/outside only; the
                    # gutter edge needs no bleed. It is left on odd
                    # pages / right on even in LTR books, reversed
                    # (right on odd, left on even) in RTL books.
                    inside = (("right" if page_no % 2 == 1 else "left")
                              if profile.rtl else
                              ("left" if page_no % 2 == 1 else "right"))
                    required_sides.pop(inside, None)
                short = {side: _round(v / 72, 4) for side, v in required_sides.items()
                         if v < required_pt - tolerance_pt}
                if short:
                    severity = "error" if profile.require_bleed_box else "warning"
                    report.add(
                        "insufficient_bleed", severity,
                        "Bleed margin is smaller than the required "
                        f"{profile.bleed_in:g} in on: "
                        + ", ".join(f"{s} ({v:g} in)" for s, v in short.items())
                        + ".",
                        page=page_no,
                        details={"margins_in": {s: _round(v / 72, 4)
                                                for s, v in margins_pt.items()},
                                 "required_bleed_in": profile.bleed_in},
                    )

        # Fonts and images for this page.
        try:
            resources = page.get("/Resources")
        except Exception:
            resources = None
        _collect_fonts(resources, page_no, fonts, set(), budget=budget)

        placed: list[dict[str, Any]] = []
        placed_objects: dict[int, dict[str, Any]] = {}
        _walk_content(page, resources, page_no, placed, placed_objects,
                      budget=budget, user_unit=user_unit)
        _collect_unplaced_images(resources, page_no, set(placed_objects),
                                 placed, set(), budget=budget)
        report.images.extend(placed)

        if color_inventory is not None:
            color_inventory.add_page(page, resources, page_no)
        if profile.content_geometry or page_checks_enabled \
                or color_inventory is not None:
            inputs = _geometry_inputs(
                profile, page_no, report.page_count or len(pages), coords,
                reference, size_source, eff_w, eff_h, rotation, user_unit,
                tolerance_pt)
            collected = geometry_mod.collect_page_elements(
                page, resources)
            if color_inventory is not None:
                color_elements.append(
                    (page_no, user_unit, collected[0]))
            if profile.content_geometry:
                detail, geometry_issues = (
                    geometry_mod.analyze_page_geometry(
                        page, resources, page_no, rotation=rotation,
                        user_unit=user_unit, collected=collected,
                        **inputs))
                report.pages[-1]["content_geometry"] = detail
                if detail["full_bleed_background"]:
                    full_bleed_pages.append(page_no)
                for code, severity, message, details in geometry_issues:
                    report.add(code, severity, message, page=page_no,
                               details=details)
            if page_checks_enabled:
                elements, status, _state = collected
                assumed_trim = None
                if (profile.trim_width_in is not None
                        and inputs["trim_source"] in (
                            "crop_box_proxy", "media_box_proxy")
                        and eff_w / 72 - profile.trim_width_in >= 0.3
                        and eff_h / 72 - profile.trim_height_in >= 0.3):
                    # Page materially larger than trim with no TrimBox
                    # and no recognised bleed pattern (e.g. a crop-
                    # marks export): assume trim centred in the page
                    # for crop-mark / white-border measurement.
                    extent = inputs["extent_box"]
                    trim_w_pt = profile.trim_width_in * 72 / user_unit
                    trim_h_pt = profile.trim_height_in * 72 / user_unit
                    if rotation in (90, 270):
                        trim_w_pt, trim_h_pt = trim_h_pt, trim_w_pt
                    inset_x = ((extent[2] - extent[0]) - trim_w_pt) / 2
                    inset_y = ((extent[3] - extent[1]) - trim_h_pt) / 2
                    if inset_x > 0 and inset_y > 0:
                        assumed_trim = (
                            extent[0] + inset_x, extent[1] + inset_y,
                            extent[2] - inset_x, extent[3] - inset_y)
                if (profile.crop_mark_check
                        and profile.trim_width_in is not None
                        and size_source != "trim_box"):
                    tol_in = max(profile.tolerance_in, 0.03)
                    if (abs(eff_w / 72
                            - (profile.trim_width_in + 0.5)) <= tol_in
                            and abs(eff_h / 72
                                    - (profile.trim_height_in + 0.5))
                            <= tol_in):
                        dimension_pages.append({
                            "page": page_no,
                            "width_in": _round(eff_w / 72, 4),
                            "height_in": _round(eff_h / 72, 4),
                            "trim_width_in": profile.trim_width_in,
                            "trim_height_in": profile.trim_height_in,
                            "excess_width_in": _round(
                                eff_w / 72 - profile.trim_width_in, 4),
                            "excess_height_in": _round(
                                eff_h / 72 - profile.trim_height_in, 4),
                        })
                page_detail = page_checks_mod.analyze_page(
                    page_no, elements, status,
                    trim_box=assumed_trim or inputs["trim_box"],
                    extent_box=inputs["extent_box"],
                    rotation=rotation, user_unit=user_unit,
                    bleed_in=profile.bleed_in,
                    bleed_edges=inputs["bleed_edges"],
                    crop_check=profile.crop_mark_check,
                    white_check=profile.white_border_check,
                    assumed_trim_box=assumed_trim)
                page_check_details.append(page_detail)
                report.pages[-1]["page_checks"] = page_detail

    if full_bleed_pages:
        report.add(
            "content_full_bleed_background", "info",
            "Full-bleed background reaching the bleed edge on "
            f"{len(full_bleed_pages)} page(s); treated as intended and "
            "exempt from safe-margin findings.",
            details={"pages": full_bleed_pages})

    if page_checks_enabled:
        summary, page_issues = page_checks_mod.finalize(
            page_check_details, len(pages), provider=profile.provider,
            crop_check=profile.crop_mark_check,
            blank_check=profile.blank_page_check,
            white_check=(profile.white_border_check
                         and profile.bleed_in > 0),
            single_sided=profile.single_sided,
            single_sided_start=profile.single_sided_start_page,
            dimension_pages=dimension_pages)
        report.page_checks = summary
        for code, severity, message, page_no, details in page_issues:
            report.add(code, severity, message, page=page_no,
                       details=details)

    if profile.provider == "ingramspark" and page_check_details:
        last = page_check_details[-1] if len(page_check_details) == \
            len(pages) else None
        if last is not None and last.get("blank") is False:
            report.add(
                "ingramspark_final_page_not_blank", "warning",
                "Final page is not blank; IngramSpark says the final "
                "page should be blank and adds one if there is none "
                "(verified 2027-01-01), which changes the page "
                "count. Blank detection is heuristic (no visible "
                "paint inside the trim).",
                page=len(pages),
                details={"source_url": profile.source_url,
                         "source_checked": profile.source_checked})
        elif last is not None and last.get("blank") is True:
            report.add(
                "ingramspark_final_page_blank", "info",
                "Final page is blank, as IngramSpark expects "
                "(verified 2027-01-01; heuristic blank detection).",
                page=len(pages),
                details={"source_url": profile.source_url,
                         "source_checked": profile.source_checked})

    if color_inventory is not None:
        for image in report.images:
            if image["dpi_certainty"] == "not_placed_or_not_modelled":
                color_inventory.add_unplaced_image(
                    image["color_space"], image["page"])
        color_summary, color_issues = color_mod.finalize(
            color_inventory, provider=profile.provider,
            profile_name=profile.name,
            min_font_pt=profile.min_font_pt,
            min_line_pt=profile.min_line_pt,
            elements_by_page=color_elements,
            intents=color_mod.output_intents(reader))
        report.color = color_summary
        for code, severity, message, page_no, details in color_issues:
            report.add(code, severity, message, page=page_no,
                       details=details)

    if budget["exceeded"]:
        report.add(
            "resource_limit_reached", "warning",
            "A cooperative resource budget (content operations, form "
            "visits, or font/image inventory size) was exhausted; the "
            "font/image inventory for this file may be incomplete.",
        )

    # Mixed page sizes across the document.
    distinct: list[tuple[float, float]] = []
    for size in page_sizes:
        if not any(abs(size[0] - d[0]) <= tolerance_pt
                   and abs(size[1] - d[1]) <= tolerance_pt for d in distinct):
            distinct.append(size)
    if len(distinct) > 1:
        severity = "warning" if profile.allow_mixed_page_sizes else "error"
        report.add(
            "mixed_page_sizes", severity,
            "Pages do not all have the same size: "
            + "; ".join(f"{w / 72:.3f} x {h / 72:.3f} in" for w, h in distinct)
            + ".",
            details={"distinct_sizes_in": [
                {"width_in": _round(w / 72, 4), "height_in": _round(h / 72, 4)}
                for w, h in distinct]},
        )

    report.fonts = sorted(fonts.values(), key=lambda f: f["name"].lower())
    for font in report.fonts:
        if font["embedded"] is False:
            if font["standard_14"] and not profile.require_embedded_fonts:
                severity, code = "info", "standard_font_not_embedded"
            elif font["standard_14"]:
                severity, code = "warning", "standard_font_not_embedded"
            else:
                severity = "error" if profile.require_embedded_fonts else "warning"
                code = "font_not_embedded"
            report.add(
                code, severity,
                f"Font '{font['name']}' is not embedded"
                + (" (PDF standard-14 font)." if font["standard_14"] else "."),
                details={"font": font["name"],
                         "certainty": font["embedding_certainty"],
                         "pages": font["pages"]},
            )
        elif font["embedded"] is None:
            report.add(
                "font_embedding_unknown", "warning",
                f"Could not confirm whether font '{font['name']}' is "
                "embedded (no inspectable FontDescriptor); verify manually.",
                details={"font": font["name"],
                         "certainty": font["embedding_certainty"],
                         "pages": font["pages"]},
            )

    # Arabic/RTL checks (v0.7.0): detection always runs; profile.rtl
    # reverses gutter/bleed sides above and enables the metadata and
    # page-order findings. Fonts are final here, so embedding
    # verdicts for fonts on Arabic pages can be reused.
    rtl_summary, rtl_issues = rtl_mod.analyze(
        reader, pages, report.fonts,
        rtl=profile.rtl, provider=profile.provider)
    report.rtl = rtl_summary
    for code, severity, message, page_no, details in rtl_issues:
        report.add(code, severity, message, page=page_no,
                   details=details)

    if profile.min_image_dpi is not None:
        for image in report.images:
            dpi = image["effective_dpi"]
            if dpi is not None and dpi < profile.min_image_dpi:
                report.add(
                    "low_image_dpi", "warning",
                    f"Image {image['width_px']}x{image['height_px']} px on "
                    f"page {image['page']} is placed at about {dpi:g} DPI, "
                    f"below the profile minimum of "
                    f"{profile.min_image_dpi:g} DPI.",
                    page=image["page"],
                    details={"effective_dpi": dpi,
                             "min_image_dpi": profile.min_image_dpi,
                             "width_px": image["width_px"],
                             "height_px": image["height_px"]},
                )
            elif dpi is None:
                report.add(
                    "image_dpi_unknown", "info",
                    f"Image {image['width_px']}x{image['height_px']} px on "
                    f"page {image['page']} has no modelled placement, so "
                    "effective DPI could not be computed.",
                    page=image["page"],
                )

    if profile.provider == "kdp-cover":
        from .kdp import SPINE_TEXT_MIN_PAGES, full_cover_size_in
        if report.page_count != 1:
            report.add("cover_not_single_page", "error",
                       f"Cover file has {report.page_count} pages; "
                       "the cover (back, spine, front) must be a "
                       "single PDF page.",
                       details={"page_count": report.page_count,
                                "source_url": profile.source_url,
                                "source_checked":
                                    profile.source_checked})
        if profile.trim_width_in is None or profile.page_count is None:
            report.add("kdp_cover_inputs_missing", "warning",
                       "KDP cover size cannot be verified without trim "
                       "size and interior page count "
                       "(--trim, --page-count, --paper).")
        else:
            expected = full_cover_size_in(profile.trim_width_in,
                                          profile.trim_height_in,
                                          profile.page_count, profile.paper)
            report.add("kdp_cover_expected", "info",
                       f"Expected KDP cover: {expected['cover_width_in']:g} x "
                       f"{expected['cover_height_in']:g} in "
                       f"(spine {expected['spine_width_in']:g} in, "
                       f"{expected['page_count']} printed pages, {profile.paper} paper).",
                       details=expected)
            if page_sizes:
                w_in, h_in = page_sizes[0][0] / 72, page_sizes[0][1] / 72
                if (abs(w_in - expected["cover_width_in"]) * 72 > tolerance_pt
                        or abs(h_in - expected["cover_height_in"]) * 72 > tolerance_pt):
                    report.add("kdp_cover_size_mismatch", "error",
                               f"Cover page is {w_in:.3f} x {h_in:.3f} in, "
                               f"expected {expected['cover_width_in']:g} x "
                               f"{expected['cover_height_in']:g} in for "
                               f"{profile.page_count} pages on "
                               f"{profile.paper} paper.",
                               page=1, details=expected)
            if profile.spine_text and not expected["spine_text_allowed"]:
                report.add("kdp_spine_text_not_allowed", "error",
                           f"Spine text requires at least "
                           f"{SPINE_TEXT_MIN_PAGES} printed pages; this book has "
                           f"{expected['page_count']}.",
                           details=expected)

    if profile.provider in ("kdp-hardcover-cover", "ingramspark-cover"):
        # Verified subset only: neither provider publishes a spine
        # formula / exact spread size on its public help pages
        # (checked 2027-01-01), so size is reported as not verified
        # rather than computed from an invented factor.
        if report.page_count != 1:
            report.add("cover_not_single_page", "error",
                       f"Cover file has {report.page_count} pages; "
                       "the cover (back, spine, front) must be a "
                       "single PDF page (verified 2027-01-01).",
                       details={"page_count": report.page_count,
                                "source_url": profile.source_url,
                                "source_checked":
                                    profile.source_checked})
        if profile.provider == "kdp-hardcover-cover":
            report.add(
                "cover_size_not_verified", "info",
                "Hardcover cover size/spine NOT verified: KDP "
                "publishes no hardcover spine factor or total-size "
                "formula on its help pages (checked 2027-01-01); "
                "use KDP's cover calculator/template generator. "
                "Verified guidance: images extend 0.51 in past "
                "the front-cover edge (wrap), text/images 0.635 "
                "in from the book edge, 0.4 in hinge kept free of "
                "text/barcode, own barcode 2 x 1.2 in at 300 DPI "
                "or KDP places one lower-right on the back cover, "
                "flatten transparencies, embed fonts, remove crop "
                "marks, minimum 300 DPI.",
                details={"wrap_in": 0.51, "hinge_in": 0.4,
                         "text_from_edge_in": 0.635,
                         "barcode_in": [2.0, 1.2],
                         "source_url": profile.source_url,
                         "source_checked": profile.source_checked})
            if (report.size_bytes is not None
                    and report.size_bytes > 40 * 1024 * 1024):
                report.add(
                    "kdp_hardcover_cover_file_large", "warning",
                    "Cover file is above KDP's recommended 40 MB "
                    "(files larger than 650 MB won't convert; "
                    "verified 2027-01-01).",
                    details={"size_bytes": report.size_bytes,
                             "source_url": profile.source_url,
                             "source_checked":
                                 profile.source_checked})
            if profile.spine_text:
                report.add(
                    "kdp_hardcover_spine_text_not_verified", "info",
                    "Spine-text eligibility for KDP hardcover is "
                    "not verified from KDP's public help pages "
                    "(checked 2027-01-01); the 79-page rule encoded "
                    "for paperback covers is not assumed to apply. "
                    "Confirm in the cover calculator/template.",
                    details={"page_count": profile.page_count,
                             "source_url": profile.source_url,
                             "source_checked":
                                 profile.source_checked})
        else:
            report.add(
                "cover_size_not_verified", "info",
                "IngramSpark cover size/spine NOT verified: no "
                "spine formula is published on its help pages "
                "(checked 2027-01-01); use IngramSpark's cover "
                "template generator for exact dimensions. "
                "Verified guidance: full spread with 0.125 in "
                "bleed on all four sides (hardcover: 0.625 in "
                "wrap), CMYK, 300 ppi, type safety 0.25 in, "
                "barcode mandatory on the back (100% black on "
                "white; leave 1.75 x 1 in free if IngramSpark "
                "places it) -- barcode presence/placement is not "
                "detected by PrintGuard.",
                details={"bleed_in": 0.125,
                         "hardcover_wrap_in": 0.625,
                         "type_safety_in": 0.25,
                         "barcode_area_in": [1.75, 1.0],
                         "source_url": profile.source_url,
                         "source_checked": profile.source_checked})
            if profile.spine_text and profile.page_count is None:
                report.add(
                    "ingramspark_cover_inputs_missing", "warning",
                    "Spine-text eligibility cannot be checked "
                    "without the interior page count "
                    "(--page-count --spine-text).")
            elif (profile.spine_text
                    and profile.page_count is not None
                    and profile.page_count < 48):
                report.add(
                    "ingramspark_spine_text_not_allowed", "error",
                    "Paperback books below 48 pages cannot contain "
                    f"spine text; this book has "
                    f"{profile.page_count} pages (verified "
                    "2027-01-01).",
                    details={"page_count": profile.page_count,
                             "source_url": profile.source_url,
                             "source_checked":
                                 profile.source_checked})

    return report
