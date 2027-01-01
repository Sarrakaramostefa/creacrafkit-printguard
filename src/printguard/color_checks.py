"""Color-space inventory, transparency, small text and thin lines.

What is measured (painted content only, parsed with pypdf):

- Vector/text paint color: the graphics-state fill/stroke color space
  at each paint operator (``f``/``S``/``B``/...), text-show operator
  (``Tj``/``TJ``/``'``/``"``) and shading (``sh``). Color-setting
  operators ``g``/``G`` (DeviceGray), ``rg``/``RG`` (DeviceRGB),
  ``k``/``K`` (DeviceCMYK), ``cs``/``CS`` (named resource or device
  name) and ``sc``/``scn``/``SC``/``SCN`` (components in the current
  space, including Pattern) are tracked through ``q``/``Q`` and nested
  Form XObjects. A color that is set but never painted is counted as
  an operator, not as painted use.
- Images: each placed image XObject's ``/ColorSpace`` (plus unplaced
  image inventory entries supplied by the caller). Array spaces
  (ICCBased, Separation, DeviceN, Indexed, CalGray/CalRGB/Lab,
  Pattern) report their family; ICCBased also reports ``/N`` and
  ``/Alternate`` when present, Separation/DeviceN the colorant names.
- Transparency/overprint: applied ExtGState (``gs``) with ``ca``/``CA``
  below 1, ``/SMask``, or a non-Normal blend mode; image ``/SMask``;
  Form/page transparency groups. Overprint (``OP``/``op`` true) is
  reported as information.
- Catalog ``/OutputIntents`` (subtype, output condition, whether a
  destination profile stream is embedded).
- Small text / thin lines: from geometry.py elements -- effective
  font size (Tf size x text-matrix scale x CTM scale x /UserUnit)
  and effective stroked line width (``w`` x CTM scale x /UserUnit),
  aggregated per file with examples.

Rule basis (verified 2027-01-01 against KDP's official help, see
kdp.py): KDP cover images should be CMYK, spot colors should be
converted to CMYK, multiple color spaces in one file are not
recommended, color profiles are not recommended and are removed
before publishing, transparencies should be flattened (cover and
interior), text at least 7 pt, lines at least 0.75 pt. KDP states no
explicit RGB-vs-CMYK rule for interior content, names no ICC profile,
and publishes no rich-black formula; those are never presented here
as KDP rules. On non-KDP profiles the same thresholds are heuristics
and are labelled as such.

IngramSpark basis (verified 2027-01-01, see ingramspark.py): cover
color space CMYK, spot colors converted to CMYK, 300 ppi; color
interior spot colors converted to CMYK, CMYK value should not
exceed 240% (documented, not measured -- no ink-coverage summing),
no registration black; B&W interior no spot colors/ICC profiles,
images grayscale. IngramSpark publishes no 7 pt / 0.75 pt minimums
on the pages checked, so its profiles disable those thresholds.
KDP hardcover cover: its help page (checked 2027-01-01) states
flatten/embed/300 DPI but no CMYK rule, so RGB there is heuristic
print guidance, not a KDP rule.

Not modelled: annotation appearance streams, Type3 glyphs, tiling
pattern content streams, soft-mask image content, DefaultGray/
DefaultRGB/DefaultCMYK remapping (presence is reported), clipping
paths (clipped-away paint is still counted), and optional-content
visibility. Counts are painted-element counts, not ink coverage.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional

MAX_COLOR_OPERATORS = 5_000_000
MAX_COLOR_FORM_VISITS = 100_000
MAX_FORM_DEPTH = 8
_EXAMPLES = 10

_FILL_OPS = {"f", "F", "f*", "B", "B*", "b", "b*"}
_STROKE_OPS = {"S", "s", "B", "B*", "b", "b*"}
_TEXT_SHOW_OPS = {"Tj", "TJ", "'", '"'}

_NAME_FAMILIES = {
    "/DeviceGray": "device_gray",
    "/DeviceRGB": "device_rgb",
    "/DeviceCMYK": "device_cmyk",
    "/Pattern": "pattern",
    "/CalGray": "calibrated_gray",
    "/CalRGB": "calibrated_rgb",
    "/Lab": "lab",
    "/ICCBased": "icc_based",
    "/Indexed": "indexed",
    "/Separation": "separation",
    "/DeviceN": "devicen",
}

# Families that make a file "RGB-ish" / "CMYK-ish" for the mixed and
# RGB-in-print findings. ICCBased/Indexed join via alternate/base.
_RGB_FAMILIES = {"device_rgb", "calibrated_rgb"}
_CMYK_FAMILIES = {"device_cmyk"}
_SPOT_FAMILIES = {"separation", "devicen"}


def _resolve(value: Any) -> Any:
    try:
        return value.get_object() if hasattr(value, "get_object") else value
    except Exception:
        return None


def _clean_name(value: Any) -> Optional[str]:
    text = str(_resolve(value))
    return text if text.startswith("/") else None


def classify_color_space(value: Any, resources: Any = None,
                         depth: int = 0) -> tuple:
    """Return (family, label, detail) for a ColorSpace entry.

    ``value`` may be a name (device name or resource name), an array
    ([family ...]), or an indirect reference to either. Unresolvable
    entries report family "unknown" -- never guessed.
    """
    if depth > 4 or value is None:
        return "unknown", None, {}
    resolved = _resolve(value)
    if isinstance(resolved, (list, tuple)):
        if not resolved:
            return "unknown", None, {}
        head = _clean_name(resolved[0])
        family = _NAME_FAMILIES.get(head or "", "unknown")
        detail: dict[str, Any] = {}
        if family == "icc_based" and len(resolved) > 1:
            stream = _resolve(resolved[1])
            try:
                if stream is not None and hasattr(stream, "get"):
                    if stream.get("/N") is not None:
                        detail["components"] = int(stream["/N"])
                    alternate = _clean_name(stream.get("/Alternate"))
                    if alternate:
                        detail["alternate"] = alternate.lstrip("/")
            except Exception:
                pass
        elif family == "separation" and len(resolved) > 1:
            colorant = _clean_name(resolved[1])
            if colorant:
                detail["colorants"] = [colorant.lstrip("/")]
            if len(resolved) > 2:
                detail["alternate"] = (
                    _clean_name(resolved[2]) or "").lstrip("/") or None
        elif family == "devicen" and len(resolved) > 1:
            names = _resolve(resolved[1])
            if isinstance(names, (list, tuple)):
                detail["colorants"] = [
                    (n or "").lstrip("/")
                    for n in (_clean_name(x) for x in names) if n]
            if len(resolved) > 2:
                detail["alternate"] = (
                    _clean_name(resolved[2]) or "").lstrip("/") or None
        elif family == "indexed" and len(resolved) > 1:
            base_family, _label, _d = classify_color_space(
                resolved[1], resources, depth + 1)
            detail["base_family"] = base_family
        elif family == "pattern" and len(resolved) > 1:
            base_family, _label, _d = classify_color_space(
                resolved[1], resources, depth + 1)
            detail["base_family"] = base_family
        return family, (head or "").lstrip("/") or None, detail
    name = _clean_name(resolved)
    if name is None:
        return "unknown", None, {}
    if name in _NAME_FAMILIES:
        return _NAME_FAMILIES[name], name.lstrip("/"), {}
    # Named resource: /Resources /ColorSpace << /CS1 [...] >>
    try:
        res = _resolve(resources)
        spaces = _resolve(res.get("/ColorSpace")) if res is not None else None
        if spaces is not None and hasattr(spaces, "get"):
            definition = spaces.get(name)
            if definition is not None:
                family, label, detail = classify_color_space(
                    definition, resources, depth + 1)
                detail = dict(detail)
                detail["resource_name"] = name.lstrip("/")
                return family, label, detail
    except Exception:
        pass
    return "unknown", name.lstrip("/"), {"resource_name": name.lstrip("/")}


def _is_rgb(family: str, detail: dict) -> bool:
    if family in _RGB_FAMILIES:
        return True
    if family == "icc_based":
        return (detail.get("alternate") == "DeviceRGB"
                or detail.get("components") == 3)
    if family in ("indexed", "pattern"):
        return detail.get("base_family") in _RGB_FAMILIES
    return False


def _is_cmyk(family: str, detail: dict) -> bool:
    if family in _CMYK_FAMILIES:
        return True
    if family == "icc_based":
        return (detail.get("alternate") == "DeviceCMYK"
                or detail.get("components") == 4)
    if family in ("indexed", "pattern"):
        return detail.get("base_family") in _CMYK_FAMILIES
    return False


@dataclass
class _Gfx:
    fill: tuple = ("device_gray", "DeviceGray", {})
    stroke: tuple = ("device_gray", "DeviceGray", {})
    render_mode: int = 0

    def copy(self) -> "_Gfx":
        return _Gfx(self.fill, self.stroke, self.render_mode)


@dataclass
class ColorInventory:
    families: dict = field(default_factory=dict)
    operator_counts: dict = field(default_factory=dict)
    transparency_count: int = 0
    transparency_pages: set = field(default_factory=set)
    transparency_kinds: set = field(default_factory=set)
    overprint_count: int = 0
    overprint_pages: set = field(default_factory=set)
    spot_colorants: set = field(default_factory=set)
    default_color_spaces: set = field(default_factory=set)
    inline_images: int = 0
    unmodelled: int = 0
    malformed: int = 0
    operators: int = 0
    form_visits: int = 0
    resource_limit: bool = False
    unreadable_pages: list = field(default_factory=list)

    def _count(self, classified: tuple, page_no: int, source: str) -> None:
        family, label, detail = classified
        entry = self.families.setdefault(family, {
            "count": 0, "pages": set(), "sources": {},
            "labels": set(), "rgb_like": False, "cmyk_like": False,
            "details": [],
        })
        entry["count"] += 1
        entry["pages"].add(page_no)
        entry["sources"][source] = entry["sources"].get(source, 0) + 1
        if label:
            entry["labels"].add(label)
        if _is_rgb(family, detail):
            entry["rgb_like"] = True
        if _is_cmyk(family, detail):
            entry["cmyk_like"] = True
        if detail and detail not in entry["details"] \
                and len(entry["details"]) < _EXAMPLES:
            entry["details"].append(detail)
        for colorant in detail.get("colorants", []):
            if family in _SPOT_FAMILIES:
                self.spot_colorants.add(colorant)

    def _operator(self, family: str) -> None:
        self.operator_counts[family] = \
            self.operator_counts.get(family, 0) + 1

    def add_unplaced_image(self, color_space_name: Optional[str],
                           page_no: int) -> None:
        """Count an image inventory entry that was never placed."""
        classified = classify_color_space(color_space_name)
        self._count(classified, page_no, "image_unplaced")

    # -- content-stream walk -------------------------------------------
    def add_page(self, page: Any, resources: Any, page_no: int) -> None:
        try:
            group = _resolve(page.get("/Group"))
            if group is not None and hasattr(group, "get") \
                    and str(group.get("/S", "")) == "/Transparency":
                self._transparency(page_no, "page_group")
        except Exception:
            pass
        try:
            self._walk(page, resources, page_no, _Gfx(), 0)
        except _ResourceLimit:
            self.resource_limit = True
        except Exception:
            self.unreadable_pages.append(page_no)

    def _transparency(self, page_no: int, kind: str) -> None:
        self.transparency_count += 1
        self.transparency_pages.add(page_no)
        self.transparency_kinds.add(kind)

    def _walk(self, owner: Any, resources: Any, page_no: int,
              gfx: _Gfx, depth: int) -> None:
        from pypdf.generic import ContentStream

        if hasattr(owner, "get_contents"):
            stream = owner.get_contents()
            if stream is None:
                return
            content = ContentStream(stream, getattr(owner, "pdf", None))
        else:
            content = ContentStream(owner, None)
        try:
            res = _resolve(resources)
        except Exception:
            res = None
        for key in ("/DefaultGray", "/DefaultRGB", "/DefaultCMYK"):
            try:
                if res is not None and res.get(key) is not None:
                    self.default_color_spaces.add(key.lstrip("/"))
            except Exception:
                pass

        def resource_dict(key: str) -> Any:
            try:
                found = _resolve(res.get(key)) if res is not None else None
                return found if found is not None else {}
            except Exception:
                return {}

        xobjects = resource_dict("/XObject")
        ext_gstates = resource_dict("/ExtGState")
        shadings = resource_dict("/Shading")
        stack: list = []

        for operands, operator in content.operations:
            self.operators += 1
            if self.operators > MAX_COLOR_OPERATORS:
                raise _ResourceLimit()
            op = (operator.decode("latin-1")
                  if isinstance(operator, bytes) else str(operator))
            try:
                if op == "q":
                    stack.append(gfx.copy())
                elif op == "Q":
                    if stack:
                        gfx = stack.pop()
                elif op == "g":
                    gfx.fill = ("device_gray", "DeviceGray", {})
                    self._operator("device_gray")
                elif op == "G":
                    gfx.stroke = ("device_gray", "DeviceGray", {})
                    self._operator("device_gray")
                elif op == "rg":
                    gfx.fill = ("device_rgb", "DeviceRGB", {})
                    self._operator("device_rgb")
                elif op == "RG":
                    gfx.stroke = ("device_rgb", "DeviceRGB", {})
                    self._operator("device_rgb")
                elif op == "k":
                    gfx.fill = ("device_cmyk", "DeviceCMYK", {})
                    self._operator("device_cmyk")
                elif op == "K":
                    gfx.stroke = ("device_cmyk", "DeviceCMYK", {})
                    self._operator("device_cmyk")
                elif op in ("cs", "CS") and operands:
                    classified = classify_color_space(operands[0], res)
                    if op == "cs":
                        gfx.fill = classified
                    else:
                        gfx.stroke = classified
                    self._operator(classified[0])
                elif op in ("sc", "scn", "SC", "SCN"):
                    # Components (or a pattern name) in current space.
                    current = gfx.fill if op.islower() else gfx.stroke
                    self._operator(current[0])
                elif op == "Tr" and operands:
                    gfx.render_mode = int(operands[0])
                elif op in _FILL_OPS or op in _STROKE_OPS:
                    if op in _FILL_OPS:
                        self._count(gfx.fill, page_no, "fill")
                    if op in _STROKE_OPS:
                        self._count(gfx.stroke, page_no, "stroke")
                elif op in _TEXT_SHOW_OPS:
                    mode = gfx.render_mode
                    if mode in (0, 2, 4, 6):
                        self._count(gfx.fill, page_no, "text")
                    if mode in (1, 2, 5, 6):
                        self._count(gfx.stroke, page_no, "text")
                    # Mode 3 (invisible) and 7 (clip only) paint
                    # nothing visible: not counted as color use.
                elif op == "sh" and operands:
                    shading = _resolve(
                        shadings.get(str(operands[0]))
                        if hasattr(shadings, "get") else None)
                    if shading is not None and hasattr(shading, "get"):
                        self._count(classify_color_space(
                            shading.get("/ColorSpace"), res),
                            page_no, "shading")
                    else:
                        self.unmodelled += 1
                elif op == "gs" and operands:
                    state = _resolve(
                        ext_gstates.get(str(operands[0]))
                        if hasattr(ext_gstates, "get") else None)
                    if state is not None and hasattr(state, "get"):
                        self._apply_extgstate(state, page_no)
                    else:
                        self.unmodelled += 1
                elif op == "Do" and operands:
                    self._do(xobjects, str(operands[0]), res,
                             page_no, gfx, depth)
                elif op == "BI":
                    self.inline_images += 1
                    self.unmodelled += 1
            except _ResourceLimit:
                raise
            except Exception:
                self.malformed += 1

    def _apply_extgstate(self, state: Any, page_no: int) -> None:
        for key in ("/ca", "/CA"):
            value = state.get(key)
            if value is not None:
                try:
                    if float(value) < 0.999:
                        self._transparency(page_no, "alpha")
                except Exception:
                    pass
        if state.get("/SMask") is not None \
                and str(_resolve(state.get("/SMask"))) != "/None":
            self._transparency(page_no, "soft_mask")
        blend = state.get("/BM")
        if blend is not None:
            names = blend if isinstance(_resolve(blend), (list, tuple)) \
                else [blend]
            if any(str(_resolve(n)) not in ("/Normal", "/Compatible")
                   for n in names):
                self._transparency(page_no, "blend_mode")
        for key in ("/OP", "/op"):
            value = state.get(key)
            if value is not None and bool(_resolve(value)):
                self.overprint_count += 1
                self.overprint_pages.add(page_no)
                break

    def _do(self, xobjects: Any, name: str, resources: Any,
            page_no: int, gfx: _Gfx, depth: int) -> None:
        ref = xobjects.get(name) if hasattr(xobjects, "get") else None
        if ref is None:
            self.unmodelled += 1
            return
        obj = _resolve(ref)
        subtype = str(obj.get("/Subtype", "")) if hasattr(obj, "get") else ""
        if subtype == "/Image":
            self._count(classify_color_space(
                obj.get("/ColorSpace"), resources), page_no, "image")
            if obj.get("/SMask") is not None:
                self._transparency(page_no, "image_soft_mask")
        elif subtype == "/Form":
            if depth >= MAX_FORM_DEPTH:
                self.unmodelled += 1
                return
            self.form_visits += 1
            if self.form_visits > MAX_COLOR_FORM_VISITS:
                raise _ResourceLimit()
            group = _resolve(obj.get("/Group"))
            if group is not None and hasattr(group, "get") \
                    and str(group.get("/S", "")) == "/Transparency":
                self._transparency(page_no, "form_group")
            self._walk(obj, obj.get("/Resources") or resources,
                       page_no, gfx.copy(), depth + 1)
        else:
            self.unmodelled += 1


class _ResourceLimit(Exception):
    pass


def output_intents(reader: Any) -> list:
    """Catalog /OutputIntents entries (never the profile bytes)."""
    result = []
    try:
        root = _resolve(reader.trailer.get("/Root"))
        intents = _resolve(root.get("/OutputIntents")) \
            if root is not None else None
        if not isinstance(intents, (list, tuple)):
            return result
        for item in intents[:20]:
            intent = _resolve(item)
            if intent is None or not hasattr(intent, "get"):
                continue
            def text(key: str) -> Optional[str]:
                value = _resolve(intent.get(key))
                return str(value)[:200] if value is not None else None
            result.append({
                "subtype": (_clean_name(intent.get("/S")) or "")
                .lstrip("/") or None,
                "output_condition_identifier":
                    text("/OutputConditionIdentifier"),
                "output_condition": text("/OutputCondition"),
                "info": text("/Info"),
                "has_dest_output_profile":
                    intent.get("/DestOutputProfile") is not None,
            })
    except Exception:
        return result
    return result


def _threshold_summary(elements_by_page: list, kind: str,
                       threshold_pt: Optional[float]) -> dict:
    """Aggregate small-text / thin-line findings from geometry elements.

    ``elements_by_page``: [(page_no, user_unit, elements), ...].
    Whitespace-only, invisible and white-painted elements are
    excluded (they print nothing legible); hairline width 0 counts.
    """
    summary: dict[str, Any] = {
        "enabled": threshold_pt is not None,
        "threshold_pt": threshold_pt,
        "count": 0,
        "pages": [],
        "min_pt": None,
        "examples": [],
    }
    if threshold_pt is None:
        return summary
    pages: set = set()
    examples: list = []
    minimum: Optional[float] = None
    for page_no, user_unit, elements in elements_by_page:
        for element in elements:
            if kind == "text":
                if element.kind != "text" or element.invisible \
                        or element.whitespace_only:
                    continue
                value = element.font_size_pt * user_unit
            else:
                if element.kind != "path" or not element.stroked \
                        or element.painted_white:
                    continue
                value = element.line_width_pt * user_unit
            if not math.isfinite(value) or value < 0:
                continue
            if value < threshold_pt - 1e-9:
                summary["count"] += 1
                pages.add(page_no)
                minimum = value if minimum is None \
                    else min(minimum, value)
                examples.append({"page": page_no,
                                 "size_pt": round(value, 3)})
    examples.sort(key=lambda e: (e["size_pt"], e["page"]))
    summary["pages"] = sorted(pages)
    summary["min_pt"] = round(minimum, 3) if minimum is not None else None
    summary["examples"] = examples[:_EXAMPLES]
    return summary


def finalize(inventory: ColorInventory, *, provider: Optional[str],
             profile_name: str, min_font_pt: Optional[float],
             min_line_pt: Optional[float], elements_by_page: list,
             intents: list) -> tuple:
    """Return (color summary dict, issue tuples).

    Issue tuples are (code, severity, message, page, details).
    """
    from .kdp import (KDP_COVER_SOURCE_URL, KDP_FONTS_SOURCE_URL,
                      KDP_MANUSCRIPT_SOURCE_URL, KDP_SOURCE_CHECKED,
                      MIN_FONT_PT, MIN_LINE_PT)

    from .ingramspark import (INGRAM_COVER_SOURCE_URL,
                              INGRAM_INTERIOR_SOURCE_URL,
                              INGRAM_SOURCE_CHECKED)
    is_kdp = provider in ("kdp-interior", "kdp-cover")
    is_kdp_hardcover = provider in ("kdp-hardcover",
                                    "kdp-hardcover-cover")
    is_ingram = provider in ("ingramspark", "ingramspark-cover")
    is_cover = provider == "kdp-cover"
    # Profiles expecting print get warnings for RGB; a generic
    # profile that opted in gets info. KDP interiors are the
    # exception (info: no explicit interior RGB rule).
    print_profile = (is_kdp or is_kdp_hardcover or is_ingram
                     or profile_name == "coloring-book")

    families: dict[str, Any] = {}
    rgb_pages: set = set()
    cmyk_pages: set = set()
    for family in sorted(inventory.families):
        entry = inventory.families[family]
        families[family] = {
            "count": entry["count"],
            "pages": sorted(entry["pages"]),
            "sources": dict(sorted(entry["sources"].items())),
            "labels": sorted(entry["labels"]),
            "rgb_like": entry["rgb_like"],
            "cmyk_like": entry["cmyk_like"],
            "details": entry["details"],
        }
        if entry["rgb_like"]:
            rgb_pages |= entry["pages"]
        if entry["cmyk_like"]:
            cmyk_pages |= entry["pages"]

    small_text = _threshold_summary(elements_by_page, "text", min_font_pt)
    thin_lines = _threshold_summary(elements_by_page, "line", min_line_pt)
    for summary, verified, source in (
            (small_text, MIN_FONT_PT, KDP_FONTS_SOURCE_URL),
            (thin_lines, MIN_LINE_PT, KDP_MANUSCRIPT_SOURCE_URL)):
        if is_kdp and summary["threshold_pt"] == verified:
            summary["rule_basis"] = "kdp"
            summary["source_url"] = source
            summary["source_checked"] = KDP_SOURCE_CHECKED
        else:
            summary["rule_basis"] = "heuristic"
            summary["source_url"] = None
            summary["source_checked"] = None

    summary = {
        "enabled": True,
        "status": ("resource_limit" if inventory.resource_limit
                   else "partial" if inventory.unreadable_pages
                   else "ok"),
        "families": families,
        "operator_counts": dict(sorted(inventory.operator_counts.items())),
        "rgb_pages": sorted(rgb_pages),
        "cmyk_pages": sorted(cmyk_pages),
        "mixed_rgb_cmyk": bool(rgb_pages and cmyk_pages),
        "spot_colorants": sorted(inventory.spot_colorants),
        "default_color_spaces": sorted(inventory.default_color_spaces),
        "transparency": {
            "count": inventory.transparency_count,
            "pages": sorted(inventory.transparency_pages),
            "kinds": sorted(inventory.transparency_kinds),
        },
        "overprint": {
            "count": inventory.overprint_count,
            "pages": sorted(inventory.overprint_pages),
        },
        "output_intents": intents,
        "small_text": small_text,
        "thin_lines": thin_lines,
        "inline_images_unmodelled": inventory.inline_images,
        "unmodelled_constructs": inventory.unmodelled,
        "malformed_operators": inventory.malformed,
        "unreadable_pages": inventory.unreadable_pages,
        "operators_seen": inventory.operators,
        "rule_basis": ("kdp" if is_kdp else
                       "ingramspark" if is_ingram else "heuristic"),
        "source_url": KDP_COVER_SOURCE_URL if is_cover else
        KDP_MANUSCRIPT_SOURCE_URL if is_kdp else
        INGRAM_COVER_SOURCE_URL if provider == "ingramspark-cover"
        else INGRAM_INTERIOR_SOURCE_URL if is_ingram else None,
        "source_checked": KDP_SOURCE_CHECKED if is_kdp else
        INGRAM_SOURCE_CHECKED if is_ingram else None,
    }

    issues: list = []
    basis = {"rule_basis": summary["rule_basis"],
             "source_url": summary["source_url"],
             "source_checked": summary["source_checked"]}

    if inventory.resource_limit or inventory.unreadable_pages:
        issues.append((
            "color_check_partial", "warning",
            "Color inventory is partial (%s); some pages or content "
            "could not be fully measured."
            % ("resource budget exhausted" if inventory.resource_limit
               else "unreadable content stream on page(s) %s"
               % ", ".join(str(p) for p in inventory.unreadable_pages)),
            None, dict(basis)))

    if rgb_pages:
        if is_cover:
            severity = "warning"
            message = (
                "RGB content painted on page(s) %s. KDP cover guidance "
                "(verified %s) says cover images should be in CMYK "
                "color and multiple color spaces in one file are not "
                "recommended; RGB colors may shift when printed. "
                "Convert to CMYK or proof carefully."
                % (", ".join(str(p) for p in sorted(rgb_pages)),
                   KDP_SOURCE_CHECKED))
        elif provider == "kdp-interior":
            severity = "info"
            message = (
                "RGB content painted on page(s) %s. KDP's interior "
                "guidance (verified %s) states no explicit RGB-vs-CMYK "
                "rule for manuscript content, so this is information, "
                "not a KDP violation; if the book prints in color, "
                "proof RGB colors, which can shift in print."
                % (", ".join(str(p) for p in sorted(rgb_pages)),
                   KDP_SOURCE_CHECKED))
        elif is_ingram:
            severity = "warning"
            message = (
                "RGB content painted on page(s) %s. IngramSpark "
                "cover color space is CMYK and color-interior spot "
                "colors must be converted to CMYK (verified %s); "
                "convert RGB to CMYK (color) or grayscale (B&W "
                "interior) before export."
                % (", ".join(str(p) for p in sorted(rgb_pages)),
                   INGRAM_SOURCE_CHECKED))
        elif provider == "kdp-hardcover":
            severity = "info"
            message = (
                "RGB content painted on page(s) %s. KDP's interior "
                "guidance (verified %s) states no explicit "
                "RGB-vs-CMYK rule for manuscript content, so this "
                "is information, not a KDP violation; proof RGB "
                "colors, which can shift in print."
                % (", ".join(str(p) for p in sorted(rgb_pages)),
                   KDP_SOURCE_CHECKED))
        elif print_profile:
            severity = "warning"
            message = (
                "RGB content painted on page(s) %s in a print "
                "profile; print is CMYK/grayscale, so RGB colors may "
                "shift. Convert to CMYK (color) or grayscale/black "
                "(black-ink interior). Heuristic print guidance, not "
                "a provider rule."
                % ", ".join(str(p) for p in sorted(rgb_pages)))
        else:
            severity = "info"
            message = (
                "RGB content painted on page(s) %s; fine for screen, "
                "may shift if printed."
                % ", ".join(str(p) for p in sorted(rgb_pages)))
        issues.append(("rgb_content_in_print_profile", severity, message,
                       None, {**basis, "pages": sorted(rgb_pages),
                              "families": sorted(
                                  f for f, e in families.items()
                                  if e["rgb_like"])}))

    if rgb_pages and cmyk_pages:
        issues.append((
            "mixed_rgb_cmyk",
            "warning" if print_profile else "info",
            "Both RGB-like and CMYK-like content are painted in one "
            "file (RGB page(s) %s; CMYK page(s) %s). Mixing color "
            "spaces can cause color variance in print%s."
            % (", ".join(str(p) for p in sorted(rgb_pages)),
               ", ".join(str(p) for p in sorted(cmyk_pages)),
               "; KDP cover guidance does not recommend multiple "
               "color spaces in one file (verified %s)"
               % KDP_SOURCE_CHECKED if is_cover else
               "; IngramSpark expects CMYK (verified %s)"
               % INGRAM_SOURCE_CHECKED if is_ingram else
               " (heuristic print guidance)"),
            None, {**basis, "rgb_pages": sorted(rgb_pages),
                   "cmyk_pages": sorted(cmyk_pages)}))

    spot = [f for f in families if f in _SPOT_FAMILIES]
    if spot:
        issues.append((
            "spot_color_present",
            "warning" if print_profile else "info",
            "Spot color space(s) %s painted%s. Spot colors are for "
            "offset printing; convert to CMYK for print-on-demand%s."
            % (", ".join(sorted(spot)),
               " (colorant(s): %s)"
               % ", ".join(summary["spot_colorants"])
               if summary["spot_colorants"] else "",
               "; KDP says spot colors are not compatible with its "
               "print-on-demand model (verified %s)"
               % KDP_SOURCE_CHECKED if is_kdp else
               "; IngramSpark requires spot colors converted to "
               "CMYK (verified %s)" % INGRAM_SOURCE_CHECKED
               if is_ingram else ""),
            None, {**basis, "families": sorted(spot),
                   "colorants": summary["spot_colorants"]}))

    if "icc_based" in families:
        issues.append((
            "icc_profile_present",
            "warning" if is_cover else "info",
            "ICC-profile-based color painted on page(s) %s.%s"
            % (", ".join(str(p) for p in families["icc_based"]["pages"]),
               " KDP does not recommend including color profiles; "
               "they are automatically removed before publishing "
               "(verified %s), so do not rely on the profile for "
               "the printed result." % KDP_SOURCE_CHECKED
               if is_kdp else
               " IngramSpark B&W interiors must not include ICC "
               "profiles; for color, spot colors convert to CMYK "
               "and PDF/X-1a:2001 is recommended (verified %s)."
               % INGRAM_SOURCE_CHECKED if is_ingram else
               " Whether the profile survives depends on the "
               "provider; proof the result."),
            None, {**basis,
                   "pages": families["icc_based"]["pages"],
                   "details": families["icc_based"]["details"]}))

    if not intents and (cmyk_pages or "icc_based" in families):
        issues.append((
            "icc_output_intent_missing", "info",
            "No OutputIntent in the document catalog, so the file "
            "does not declare its intended print condition.%s"
            % (" KDP names no ICC profile and removes color "
               "profiles before publishing (verified %s), so this "
               "is expected for KDP and not a defect."
               % KDP_SOURCE_CHECKED if is_kdp else
               " IngramSpark recommends PDF/X-1a:2001 export "
               "(verified %s), which would normally declare one; "
               "PrintGuard does not validate PDF/X conformance."
               % INGRAM_SOURCE_CHECKED if is_ingram else
               " A PDF/X workflow would require one; generic print "
               "may not."),
            None, dict(basis)))

    if inventory.transparency_count:
        issues.append((
            "transparency_present",
            "warning" if print_profile else "info",
            "Transparency painted on page(s) %s (%s). Flatten "
            "transparencies before print%s; unflattened transparency "
            "can print with missing or distorted content."
            % (", ".join(str(p)
                         for p in sorted(inventory.transparency_pages)),
               ", ".join(sorted(inventory.transparency_kinds)),
               " (KDP cover and interior guidance, verified %s)"
               % KDP_SOURCE_CHECKED if is_kdp else
               " (KDP hardcover cover guidance says flatten all "
               "transparencies, verified %s)" % KDP_SOURCE_CHECKED
               if provider == "kdp-hardcover-cover" else
               " (IngramSpark recommends PDF/X-1a:2001 export, "
               "verified %s; flattening itself is heuristic print "
               "guidance)" % INGRAM_SOURCE_CHECKED if is_ingram
               else " (heuristic print guidance)"),
            None, {**basis,
                   "pages": sorted(inventory.transparency_pages),
                   "kinds": sorted(inventory.transparency_kinds),
                   "count": inventory.transparency_count}))

    if inventory.overprint_count:
        issues.append((
            "overprint_present", "info",
            "Overprint is switched on by an applied graphics state "
            "on page(s) %s; verify this is intentional, as overprint "
            "preview and print results can differ."
            % ", ".join(str(p) for p in sorted(inventory.overprint_pages)),
            None, {**basis,
                   "pages": sorted(inventory.overprint_pages),
                   "count": inventory.overprint_count}))

    if small_text["count"]:
        kdp_basis = small_text["rule_basis"] == "kdp"
        issues.append((
            "small_text", "warning",
            "%d text element(s) below %g pt effective size "
            "(smallest %g pt, page(s) %s).%s Invisible and "
            "whitespace-only text is excluded."
            % (small_text["count"], small_text["threshold_pt"],
               small_text["min_pt"],
               ", ".join(str(p) for p in small_text["pages"]),
               " KDP requires a minimum font size of 7 points "
               "(verified %s)." % KDP_SOURCE_CHECKED if kdp_basis
               else " Heuristic threshold, not a provider rule."),
            None, {"rule_basis": small_text["rule_basis"],
                   "source_url": small_text["source_url"],
                   "source_checked": small_text["source_checked"],
                   "threshold_pt": small_text["threshold_pt"],
                   "count": small_text["count"],
                   "pages": small_text["pages"],
                   "min_pt": small_text["min_pt"],
                   "examples": small_text["examples"]}))

    if thin_lines["count"]:
        kdp_basis = thin_lines["rule_basis"] == "kdp"
        issues.append((
            "thin_line", "warning",
            "%d stroked path(s) below %g pt effective line width "
            "(thinnest %g pt, page(s) %s).%s Crop-mark-like lines "
            "are included in this aggregate."
            % (thin_lines["count"], thin_lines["threshold_pt"],
               thin_lines["min_pt"],
               ", ".join(str(p) for p in thin_lines["pages"]),
               " KDP gives lines a minimum thickness of 0.75 point "
               "(verified %s)." % KDP_SOURCE_CHECKED if kdp_basis
               else " Heuristic threshold, not a provider rule."),
            None, {"rule_basis": thin_lines["rule_basis"],
                   "source_url": thin_lines["source_url"],
                   "source_checked": thin_lines["source_checked"],
                   "threshold_pt": thin_lines["threshold_pt"],
                   "count": thin_lines["count"],
                   "pages": thin_lines["pages"],
                   "min_pt": thin_lines["min_pt"],
                   "examples": thin_lines["examples"]}))

    return summary, issues
