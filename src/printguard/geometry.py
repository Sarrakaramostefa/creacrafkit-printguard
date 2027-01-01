"""Content-geometry measurement: where painted content sits vs. trim.

This module parses page content streams with pypdf and measures bounding
boxes for text, placed images, and painted paths, then compares them with
the trim box, the safe (outside/top/bottom) margin, and the gutter
(inside) margin. It is a measurement aid, not a renderer:

- Text width uses the font's declared glyph widths when available
  (``/Widths`` for simple fonts, ``/W`` + ``/DW`` for CID fonts);
  otherwise a conservative 0.6 em per character estimate is used and the
  result is labelled approximate. Glyph ascent/descent come from the
  FontDescriptor when present, else 0.8/-0.2 em (also approximate).
  Kerning, ligatures, ``/Differences`` encodings, and italic overhang are
  not modelled, so a text box can differ from the rendered ink by a
  small amount. That is why margin findings are warnings, not errors,
  except text that crosses the trim edge itself.
- Path bounding boxes use path construction points, including Bezier
  control points, which can overestimate the painted curve. Stroked
  paths are expanded by half the line width (miter joins ignored).
- Clipping paths (``W``/``W*``), transparency/alpha, patterns, shading
  (``sh``), inline images (``BI``..``EI``), Type3 glyphs, annotations,
  and optional-content visibility are not modelled. Content hidden only
  by a clip or by transparency is still measured; invisible text
  (rendering mode 3) and whitespace-only text are measured too, because
  KDP's Print Previewer is documented to flag invisible characters and
  spaces outside the margins.

KDP rules encoded by the caller (verified 2027-01-01 against KDP's
official help, see kdp.py): bleed objects must extend 0.125 in past the
trim line on the top, bottom, and outside edges; top/bottom/outside
margins are at least 0.25 in without bleed and 0.375 in with bleed; the
inside (gutter) margin depends on page count (0.375-0.875 in); text must
stay within the margins and may not bleed; in left-to-right books odd
pages are right-hand pages (gutter on the left) and even pages are
left-hand pages (gutter on the right). Right-to-left books reverse
this (KDP RTL pagination, verified 2027-01-01: odd numbers on left
pages, even numbers on right pages), so with rtl=True odd pages have
the gutter on the right and even pages on the left; every margin and
bleed-edge message then names the reversed side. For non-KDP profiles
the same numbers are only heuristic defaults and are labelled as such.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional

POINTS_PER_INCH = 72.0
MM_PER_INCH = 25.4

# Cooperative per-page budgets. Exhaustion is reported as
# content_geometry_resource_limit with partial results, never a crash.
MAX_GEOMETRY_OPERATORS_PER_PAGE = 250_000
MAX_GEOMETRY_ELEMENTS_PER_PAGE = 50_000
MAX_GEOMETRY_FORM_VISITS_PER_PAGE = 10_000
MAX_FORM_DEPTH = 8

_EPS_PT = 0.5  # tolerance when deciding an edge is crossed / reached
_ESTIMATED_CHAR_WIDTH = 600.0  # thousandths of an em, conservative
_DEFAULT_ASCENT = 800.0
_DEFAULT_DESCENT = -200.0

Matrix = tuple  # (a, b, c, d, e, f): x' = a*x + c*y + e, y' = b*x + d*y + f
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

_PAINT_OPS = {"S", "s", "f", "F", "f*", "B", "B*", "b", "b*"}
_STROKE_OPS = {"S", "s", "B", "B*", "b", "b*"}

# Display edge reached by each unrotated edge, per /Rotate (clockwise).
_EDGE_MAP = {
    0: {"left": "left", "bottom": "bottom", "right": "right", "top": "top"},
    90: {"left": "top", "bottom": "left", "right": "bottom", "top": "right"},
    180: {"left": "right", "bottom": "top", "right": "left", "top": "bottom"},
    270: {"left": "bottom", "bottom": "right", "right": "top", "top": "left"},
}


def _compose(first: Matrix, second: Matrix) -> Matrix:
    """Matrix that applies ``first`` and then ``second``."""
    a1, b1, c1, d1, e1, f1 = first
    a2, b2, c2, d2, e2, f2 = second
    return (
        a1 * a2 + b1 * c2,
        a1 * b2 + b1 * d2,
        c1 * a2 + d1 * c2,
        c1 * b2 + d1 * d2,
        e1 * a2 + f1 * c2 + e2,
        e1 * b2 + f1 * d2 + f2,
    )


def _apply(matrix: Matrix, x: float, y: float) -> tuple:
    a, b, c, d, e, f = matrix
    return (a * x + c * y + e, b * x + d * y + f)


def _bbox_of_points(points: list) -> Optional[tuple]:
    finite = [(x, y) for x, y in points
              if math.isfinite(x) and math.isfinite(y)]
    if not finite:
        return None
    xs = [p[0] for p in finite]
    ys = [p[1] for p in finite]
    return (min(xs), min(ys), max(xs), max(ys))


def _round(value: float, digits: int = 2) -> float:
    return round(float(value), digits)


class _ResourceLimit(Exception):
    pass


@dataclass
class _Element:
    kind: str  # "text" | "image" | "path"
    bbox: tuple  # unrotated page space, points
    invisible: bool = False
    whitespace_only: bool = False
    approximate: bool = False
    # Straight construction segments ((x1,y1,x2,y2), ...) for paths;
    # used by crop-mark detection (page_checks.py). Curve control
    # points produce segments too, but those are rarely axis-aligned
    # thin lines at a trim corner, which is what detection requires.
    segments: tuple = ()
    # Painted (near-)white via g/rg/k colour operators we model.
    # Unknown colour spaces report False (not assumed white).
    painted_white: bool = False
    line_width_pt: float = 1.0
    # Effective font size in page-space points (Tf size x text-matrix
    # scale x CTM scale; /UserUnit applied by the caller), text only.
    font_size_pt: float = 0.0
    # True when the path paint operator strokes (S/s/B/B*/b/b*).
    stroked: bool = False


@dataclass
class _FontInfo:
    widths: dict = field(default_factory=dict)  # char code -> width (1/1000 em)
    missing_width: Optional[float] = None
    ascent: float = _DEFAULT_ASCENT
    descent: float = _DEFAULT_DESCENT
    cid: bool = False
    approximate: bool = True


def _font_info(font: Any) -> _FontInfo:
    info = _FontInfo()
    try:
        subtype = str(font.get("/Subtype", ""))
        info.cid = subtype == "/Type0"
        target = font
        descendants = font.get("/DescendantFonts")
        if descendants:
            try:
                target = descendants[0].get_object()
            except Exception:
                target = font
        descriptor = target.get("/FontDescriptor") or font.get("/FontDescriptor")
        if descriptor is not None:
            descriptor = descriptor.get_object()
            if descriptor.get("/Ascent") is not None:
                info.ascent = float(descriptor["/Ascent"])
            if descriptor.get("/Descent") is not None:
                info.descent = float(descriptor["/Descent"])
            if descriptor.get("/MissingWidth") is not None:
                info.missing_width = float(descriptor["/MissingWidth"])
        widths = target.get("/Widths") or font.get("/Widths")
        if widths is not None:
            first = int(target.get("/FirstChar")
                        or font.get("/FirstChar") or 0)
            for offset, width in enumerate(widths):
                info.widths[first + offset] = float(width)
        w_array = target.get("/W")
        if w_array is not None:
            items = list(w_array)
            i = 0
            while i < len(items):
                start = int(items[i])
                nxt = items[i + 1] if i + 1 < len(items) else None
                if isinstance(nxt, (list, tuple)) or hasattr(nxt, "__iter__") \
                        and not isinstance(nxt, (str, bytes)):
                    for offset, width in enumerate(nxt):
                        info.widths[start + offset] = float(width)
                    i += 2
                elif i + 2 < len(items):
                    end, width = int(items[i + 1]), float(items[i + 2])
                    # Bound the expansion of a hostile range.
                    for code in range(start, min(end, start + 65535) + 1):
                        info.widths[code] = width
                    i += 3
                else:
                    break
        dw = target.get("/DW")
        if dw is not None:
            info.missing_width = float(dw)
        info.approximate = not info.widths
    except Exception:
        return _FontInfo()
    return info


def _font_map(resources: Any) -> dict:
    result: dict = {}
    try:
        if resources is None:
            return result
        fonts = resources.get_object().get("/Font")
        if fonts is None:
            return result
        for name, ref in fonts.get_object().items():
            try:
                result[str(name)] = _font_info(ref.get_object())
            except Exception:
                continue
    except Exception:
        return result
    return result


def _string_bytes(value: Any) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode("latin-1", "replace")
    return b""


def _char_codes(data: bytes, cid: bool) -> list:
    if not cid:
        return list(data)
    codes = []
    for i in range(0, len(data) - 1, 2):
        codes.append((data[i] << 8) | data[i + 1])
    if len(data) % 2:
        codes.append(data[-1])
    return codes


@dataclass
class _State:
    elements: list = field(default_factory=list)
    operations: int = 0
    form_visits: int = 0
    malformed_operators: int = 0
    unmodelled: int = 0
    text_approximate: bool = False

    def add(self, element: _Element) -> None:
        if len(self.elements) >= MAX_GEOMETRY_ELEMENTS_PER_PAGE:
            raise _ResourceLimit()
        self.elements.append(element)


@dataclass
class _Graphics:
    ctm: Matrix = IDENTITY
    line_width: float = 1.0
    font_name: Optional[str] = None
    font_size: float = 0.0
    char_spacing: float = 0.0
    word_spacing: float = 0.0
    horiz_scale: float = 100.0
    leading: float = 0.0
    render_mode: int = 0
    rise: float = 0.0
    fill_white: bool = False
    stroke_white: bool = False

    def copy(self) -> "_Graphics":
        return _Graphics(**self.__dict__)


def _text_element(state: _State, gfx: _Graphics, fonts: dict,
                  text_matrix: Matrix, segments: list) -> Matrix:
    """Measure one Tj/TJ show operation; return the advanced text matrix.

    ``segments`` is a list of (bytes, tj_adjustment_thousandths) where the
    adjustment is the TJ number preceding the string (0 for plain Tj).
    """
    info = fonts.get(gfx.font_name or "", _FontInfo())
    total_width = 0.0  # thousandths of an em, including TJ adjustments
    char_count = 0
    space_count = 0
    visible = False
    approximate = info.approximate
    for data, adjustment in segments:
        total_width -= adjustment
        for code in _char_codes(data, info.cid):
            char_count += 1
            if code == 32:
                space_count += 1
            else:
                visible = True
            width = info.widths.get(code, info.missing_width)
            if width is None:
                width = _ESTIMATED_CHAR_WIDTH
                approximate = True
            total_width += width
    if char_count == 0 or gfx.font_size <= 0:
        return text_matrix
    scale_x = gfx.font_size * gfx.horiz_scale / 100.0
    advance = ((total_width / 1000.0) * scale_x
               + (gfx.char_spacing * char_count
                  + gfx.word_spacing * space_count)
               * gfx.horiz_scale / 100.0)
    if advance != 0 or visible:
        width_em = advance / scale_x if scale_x else 0.0
        # Glyph-space corners (em units) -> font scaling -> text matrix
        # -> CTM. Descent/ascent bound the ink approximately.
        matrix = _compose(
            _compose((scale_x, 0.0, 0.0, gfx.font_size, 0.0, gfx.rise),
                     text_matrix),
            gfx.ctm)
        corners = [_apply(matrix, x, y)
                   for x in (0.0, width_em)
                   for y in (info.descent / 1000.0, info.ascent / 1000.0)]
        bbox = _bbox_of_points(corners)
        if bbox is not None:
            # Effective size: Tf size scaled by the text matrix and
            # CTM vertical axes (rotation-safe via vector length).
            _a, _b, c_tm, d_tm, _e, _f = text_matrix
            a_ctm, b_ctm, c_ctm, d_ctm, _e2, _f2 = gfx.ctm
            vy_x = a_ctm * c_tm + c_ctm * d_tm
            vy_y = b_ctm * c_tm + d_ctm * d_tm
            effective_pt = abs(gfx.font_size) * math.hypot(vy_x, vy_y)
            state.add(_Element(
                "text", bbox,
                invisible=(gfx.render_mode == 3),
                whitespace_only=not visible,
                approximate=approximate,
                painted_white=gfx.fill_white,
                font_size_pt=effective_pt))
            if approximate:
                state.text_approximate = True
    return _compose((1.0, 0.0, 0.0, 1.0, advance, 0.0), text_matrix)


def _walk(state: _State, stream_owner: Any, resources: Any,
          gfx: _Graphics, depth: int) -> None:
    """Walk one content stream (page or Form XObject)."""
    from pypdf.generic import ContentStream

    if hasattr(stream_owner, "get_contents"):
        stream = stream_owner.get_contents()
        if stream is None:
            return
        content = ContentStream(stream, getattr(stream_owner, "pdf", None))
    else:
        content = ContentStream(stream_owner, None)
    operations = content.operations

    try:
        resources = resources.get_object() if resources is not None else None
        xobjects = resources.get("/XObject") if resources is not None else None
        xobjects = xobjects.get_object() if xobjects is not None else {}
    except Exception:
        xobjects = {}
    fonts = _font_map(resources)

    stack: list = []
    path_subpaths: list = []  # list of point lists, one per subpath
    text_matrix: Matrix = IDENTITY
    line_matrix: Matrix = IDENTITY
    in_text = False

    for operands, operator in operations:
        state.operations += 1
        if state.operations > MAX_GEOMETRY_OPERATORS_PER_PAGE:
            raise _ResourceLimit()
        op = (operator.decode("latin-1") if isinstance(operator, bytes)
              else str(operator))
        try:
            if op == "q":
                stack.append(gfx.copy())
            elif op == "Q":
                if stack:
                    gfx = stack.pop()
            elif op == "cm" and len(operands) == 6:
                matrix = tuple(float(v) for v in operands)
                gfx.ctm = _compose(matrix, gfx.ctm)
            elif op == "w" and operands:
                gfx.line_width = float(operands[0])
            elif op == "BT":
                in_text = True
                text_matrix = line_matrix = IDENTITY
            elif op == "ET":
                in_text = False
            elif op == "Tf" and len(operands) == 2:
                gfx.font_name = str(operands[0])
                gfx.font_size = float(operands[1])
            elif op == "Tc" and operands:
                gfx.char_spacing = float(operands[0])
            elif op == "Tw" and operands:
                gfx.word_spacing = float(operands[0])
            elif op == "Tz" and operands:
                gfx.horiz_scale = float(operands[0])
            elif op == "TL" and operands:
                gfx.leading = float(operands[0])
            elif op == "Tr" and operands:
                gfx.render_mode = int(operands[0])
            elif op == "Ts" and operands:
                gfx.rise = float(operands[0])
            elif op in ("Td", "TD") and len(operands) == 2:
                tx, ty = float(operands[0]), float(operands[1])
                if op == "TD":
                    gfx.leading = -ty
                line_matrix = _compose((1.0, 0.0, 0.0, 1.0, tx, ty),
                                       line_matrix)
                text_matrix = line_matrix
            elif op == "Tm" and len(operands) == 6:
                text_matrix = line_matrix = tuple(
                    float(v) for v in operands)
            elif op == "T*":
                line_matrix = _compose(
                    (1.0, 0.0, 0.0, 1.0, 0.0, -gfx.leading), line_matrix)
                text_matrix = line_matrix
            elif op == "Tj" and operands:
                text_matrix = _text_element(
                    state, gfx, fonts, text_matrix,
                    [(_string_bytes(operands[0]), 0.0)])
            elif op == "TJ" and operands:
                segments = []
                adjustment = 0.0
                for item in operands[0]:
                    if isinstance(item, (int, float)):
                        adjustment = float(item)
                    else:
                        segments.append((_string_bytes(item), adjustment))
                        adjustment = 0.0
                text_matrix = _text_element(state, gfx, fonts, text_matrix,
                                            segments)
            elif op in ("'", '"') and operands:
                if op == '"' and len(operands) == 3:
                    gfx.word_spacing = float(operands[0])
                    gfx.char_spacing = float(operands[1])
                    text = operands[2]
                else:
                    text = operands[0]
                line_matrix = _compose(
                    (1.0, 0.0, 0.0, 1.0, 0.0, -gfx.leading), line_matrix)
                text_matrix = _text_element(
                    state, gfx, fonts, line_matrix,
                    [(_string_bytes(text), 0.0)])
                line_matrix = text_matrix
            elif op == "Do" and operands:
                _do_xobject(state, gfx, xobjects, str(operands[0]),
                            resources, depth)
            elif op == "re" and len(operands) == 4:
                x, y, w, h = (float(v) for v in operands)
                corners = [_apply(gfx.ctm, px, py) for px, py in
                           ((x, y), (x + w, y), (x + w, y + h),
                            (x, y + h), (x, y))]
                path_subpaths.append(corners)
            elif op == "m" and len(operands) == 2:
                path_subpaths.append([_apply(
                    gfx.ctm, float(operands[0]), float(operands[1]))])
            elif op == "l" and len(operands) == 2:
                point = _apply(gfx.ctm, float(operands[0]),
                               float(operands[1]))
                if path_subpaths:
                    path_subpaths[-1].append(point)
                else:
                    path_subpaths.append([point])
            elif op == "c" and len(operands) == 6:
                for i in (0, 2, 4):
                    point = _apply(gfx.ctm, float(operands[i]),
                                   float(operands[i + 1]))
                    if not path_subpaths:
                        path_subpaths.append([])
                    path_subpaths[-1].append(point)
            elif op in ("v", "y") and len(operands) == 4:
                for i in (0, 2):
                    point = _apply(gfx.ctm, float(operands[i]),
                                   float(operands[i + 1]))
                    if not path_subpaths:
                        path_subpaths.append([])
                    path_subpaths[-1].append(point)
            elif op == "h":
                if path_subpaths and path_subpaths[-1]:
                    path_subpaths[-1].append(path_subpaths[-1][0])
            elif op in _PAINT_OPS or op == "n":
                path_points = [pt for sub in path_subpaths for pt in sub]
                if op in _PAINT_OPS and path_points:
                    bbox = _bbox_of_points(path_points)
                    if bbox is not None:
                        a, b, c, d, _e, _f = gfx.ctm
                        scale = max(math.hypot(a, b), math.hypot(c, d),
                                    1e-9)
                        if op in _STROKE_OPS:
                            expand = (abs(gfx.line_width) / 2.0) * scale
                            bbox = (bbox[0] - expand, bbox[1] - expand,
                                    bbox[2] + expand, bbox[3] + expand)
                        segments = tuple(
                            (p1[0], p1[1], p2[0], p2[1])
                            for sub in path_subpaths
                            for p1, p2 in zip(sub, sub[1:])
                            if p1 != p2)
                        if op in ("f", "F", "f*"):
                            white = gfx.fill_white
                        elif op in ("S", "s"):
                            white = gfx.stroke_white
                        else:  # fill + stroke
                            white = gfx.fill_white and gfx.stroke_white
                        state.add(_Element(
                            "path", bbox, segments=segments,
                            painted_white=white,
                            line_width_pt=abs(gfx.line_width) * scale,
                            stroked=op in _STROKE_OPS))
                path_subpaths = []
            elif op in ("g", "G") and operands:
                # DeviceGray: 1 is white.
                if op == "g":
                    gfx.fill_white = float(operands[0]) >= 0.99
                else:
                    gfx.stroke_white = float(operands[0]) >= 0.99
            elif op in ("rg", "RG") and len(operands) == 3:
                white = all(float(v) >= 0.99 for v in operands)
                if op == "rg":
                    gfx.fill_white = white
                else:
                    gfx.stroke_white = white
            elif op in ("k", "K") and len(operands) == 4:
                white = all(float(v) <= 0.01 for v in operands)
                if op == "k":
                    gfx.fill_white = white
                else:
                    gfx.stroke_white = white
            elif op in ("CS", "cs", "SC", "SCN", "sc", "scn"):
                # Colour space we do not model: never assume white.
                if op in ("cs", "sc", "scn"):
                    gfx.fill_white = False
                else:
                    gfx.stroke_white = False
            elif op in ("W", "W*", "sh", "BI", "MP", "DP", "BMC", "BDC",
                        "EMC", "gs", "ri", "i", "J", "j", "M", "d",
                        "BX", "EX"):
                if op in ("W", "W*", "sh", "BI"):
                    # Clipping, shading, inline images: not modelled.
                    state.unmodelled += 1
            elif in_text:
                state.malformed_operators += 1
            else:
                state.unmodelled += 1
        except _ResourceLimit:
            raise
        except Exception:
            state.malformed_operators += 1


def _do_xobject(state: _State, gfx: _Graphics, xobjects: Any, name: str,
                resources: Any, depth: int) -> None:
    ref = xobjects.get(name) if hasattr(xobjects, "get") else None
    if ref is None:
        state.unmodelled += 1
        return
    obj = ref.get_object()
    subtype = str(obj.get("/Subtype", ""))
    if subtype == "/Image":
        corners = [_apply(gfx.ctm, x, y)
                   for x in (0.0, 1.0) for y in (0.0, 1.0)]
        bbox = _bbox_of_points(corners)
        if bbox is not None:
            state.add(_Element("image", bbox))
    elif subtype == "/Form":
        if depth >= MAX_FORM_DEPTH:
            state.unmodelled += 1
            return
        state.form_visits += 1
        if state.form_visits > MAX_GEOMETRY_FORM_VISITS_PER_PAGE:
            raise _ResourceLimit()
        inner = gfx.copy()
        form_matrix = obj.get("/Matrix")
        if form_matrix is not None and len(form_matrix) == 6:
            inner.ctm = _compose(
                tuple(float(v) for v in form_matrix), gfx.ctm)
        try:
            _walk(state, obj, obj.get("/Resources") or resources,
                  inner, depth + 1)
        except _ResourceLimit:
            raise
        except Exception:
            state.malformed_operators += 1
    else:
        state.unmodelled += 1


def collect_page_elements(page: Any, resources: Any) -> tuple:
    """Collect painted elements for one page: (elements, status, stats).

    Shared by the content-geometry check and page_checks.py (crop
    marks, blank pages, white borders, single-sided pattern) so a page
    is only parsed once when both run. Status is "ok", "unreadable" or
    "resource_limit" (partial elements).
    """
    state = _State()
    status = "ok"
    try:
        _walk(state, page, resources, _Graphics(), 0)
    except _ResourceLimit:
        status = "resource_limit"
    except Exception:
        status = "unreadable"
    return state.elements, status, state


def analyze_page_geometry(page: Any, resources: Any, page_no: int, *,
                          trim_box: tuple, trim_source: str,
                          extent_box: tuple, rotation: int,
                          user_unit: float, safe_margin_in: float,
                          gutter_margin_in: float, bleed_in: float,
                          bleed_edges: set, rule_basis: str,
                          source_url: Optional[str] = None,
                          source_checked: Optional[str] = None,
                          rtl: bool = False,
                          collected: Optional[tuple] = None) -> tuple:
    """Measure one page; return (detail dict, issue tuples).

    Issue tuples are (code, severity, message, details); the caller adds
    the page number. ``bleed_edges`` uses display-edge names
    (left/right/top/bottom after /Rotate). Left-to-right book by
    default: odd pages are right-hand (gutter left), even pages
    left-hand. With ``rtl=True`` the sides reverse: odd pages are
    left-hand (gutter right), even pages right-hand (gutter left).
    """
    if collected is not None:
        _elements, status, state = collected
    else:
        _elements, status, state = collect_page_elements(page, resources)

    edge_map = _EDGE_MAP.get(rotation % 360, _EDGE_MAP[0])
    gutter_side = ("right" if page_no % 2 == 1 else "left") if rtl \
        else ("left" if page_no % 2 == 1 else "right")
    outside_side = "right" if gutter_side == "left" else "left"
    pt_per_mm = POINTS_PER_INCH / MM_PER_INCH / user_unit

    def to_mm(distance_pt: float) -> float:
        return _round(distance_pt / pt_per_mm, 2)

    def distances(bbox: tuple) -> dict:
        """Signed distance from bbox to each display trim edge, in pt.

        Positive = inside the trim; negative = beyond that trim edge.
        """
        raw = {
            "left": bbox[0] - trim_box[0],
            "bottom": bbox[1] - trim_box[1],
            "right": trim_box[2] - bbox[2],
            "top": trim_box[3] - bbox[3],
        }
        return {edge_map[edge]: value for edge, value in raw.items()}

    # How far the page extent reaches beyond trim on each display edge.
    extent_raw = {
        "left": trim_box[0] - extent_box[0],
        "bottom": trim_box[1] - extent_box[1],
        "right": extent_box[2] - trim_box[2],
        "top": extent_box[3] - trim_box[3],
    }
    extent_beyond = {edge_map[e]: v for e, v in extent_raw.items()}
    bleed_pt = bleed_in * POINTS_PER_INCH / user_unit
    safe_pt = safe_margin_in * POINTS_PER_INCH / user_unit
    gutter_pt = gutter_margin_in * POINTS_PER_INCH / user_unit

    def reaches_bleed(dist: dict, edge: str) -> bool:
        """Element extends at least to the bleed edge on ``edge``.

        If the page itself provides less bleed area than required, an
        element reaching the page extent counts as clean here; the
        short bleed area is reported separately as insufficient_bleed.
        """
        beyond = -dist[edge]
        available = extent_beyond[edge]
        return (available > _EPS_PT
                and beyond >= min(bleed_pt, available) - _EPS_PT)

    counts = {"text": 0, "image": 0, "path": 0}
    full_bleed_background = False
    clean_bleed_elements = 0
    live_bboxes: list = []
    violations: dict = {"crosses": [], "too_close": [], "gutter": []}
    text_crosses = False

    for element in state.elements:
        counts[element.kind] += 1
        dist = distances(element.bbox)
        crossed = [e for e, v in dist.items() if v < -_EPS_PT]
        covers_trim = all(v <= _EPS_PT for v in dist.values())
        if (element.kind != "text" and covers_trim
                and all(reaches_bleed(dist, e) for e in bleed_edges)
                and all(e in bleed_edges for e in crossed)):
            # Background reaching the bleed edge (or exactly covering a
            # no-bleed trim): intended, exempt from margin findings.
            full_bleed_background = True
            continue
        live_bboxes.append(element.bbox)
        clean_edges = set()
        if element.kind != "text":
            clean_edges = {e for e in crossed
                           if e in bleed_edges and reaches_bleed(dist, e)}
            if crossed and len(clean_edges) == len(crossed):
                clean_bleed_elements += 1
        bad_crossed = [e for e in crossed if e not in clean_edges]
        entry_base = {
            "kind": element.kind,
            "invisible": element.invisible,
            "whitespace_only": element.whitespace_only,
            "approximate": element.approximate,
            "distances_mm": {e: to_mm(v) for e, v in sorted(dist.items())},
        }
        if bad_crossed:
            if element.kind == "text":
                text_crosses = True
            violations["crosses"].append(
                {**entry_base, "edges": sorted(bad_crossed)})
            continue  # crossing is the finding; do not double-report
        for edge, value in dist.items():
            if edge in clean_edges:
                continue
            if edge == gutter_side:
                if value < gutter_pt - _EPS_PT:
                    violations["gutter"].append(
                        {**entry_base, "edge": edge,
                         "distance_mm": to_mm(value),
                         "required_mm": to_mm(gutter_pt)})
            elif value < safe_pt - _EPS_PT:
                violations["too_close"].append(
                    {**entry_base, "edge": edge,
                     "distance_mm": to_mm(value),
                     "required_mm": to_mm(safe_pt)})

    def union(bboxes: list) -> Optional[tuple]:
        if not bboxes:
            return None
        return (min(b[0] for b in bboxes), min(b[1] for b in bboxes),
                max(b[2] for b in bboxes), max(b[3] for b in bboxes))

    all_bbox = union([e.bbox for e in state.elements])
    live_bbox = union(live_bboxes)

    def bbox_dict(bbox: Optional[tuple]) -> Optional[dict]:
        if bbox is None:
            return None
        return {
            "x0_pt": _round(bbox[0]), "y0_pt": _round(bbox[1]),
            "x1_pt": _round(bbox[2]), "y1_pt": _round(bbox[3]),
            "distances_to_trim_mm": {
                e: to_mm(v) for e, v in sorted(distances(bbox).items())},
        }

    basis_note = {
        "kdp": "KDP margin/bleed rules verified %s (%s); text must stay "
               "within the margins and may not bleed."
               % (source_checked, source_url),
        "ingramspark": "IngramSpark recommended margins verified %s "
                       "(%s): minimum 0.5 in from final trim on all "
                       "sides; bleed 0.125 in except the bind side."
                       % (source_checked, source_url),
        "heuristic": "Heuristic safe/gutter margins (not a provider "
                     "rule): %.3f in outside/top/bottom, %.3f in gutter."
                     % (safe_margin_in, gutter_margin_in),
        "custom": "Margins from the profile configuration.",
    }.get(rule_basis, rule_basis)

    detail = {
        "enabled": True,
        "status": status if state.elements or status != "ok" else "no_content",
        "trim_source": trim_source,
        "rtl": rtl,
        "reading_direction": "rtl" if rtl else "ltr",
        "gutter_side": gutter_side,
        "outside_side": outside_side,
        "rule_basis": rule_basis,
        "basis_note": basis_note,
        "source_url": source_url if rule_basis in ("kdp",
                                                   "ingramspark")
        else None,
        "source_checked": source_checked if rule_basis in (
            "kdp", "ingramspark") else None,
        "safe_margin_mm": to_mm(safe_pt),
        "gutter_margin_mm": to_mm(gutter_pt),
        "bleed_mm": to_mm(bleed_pt),
        "elements_measured": len(state.elements),
        "element_counts": counts,
        "content_bbox": bbox_dict(all_bbox),
        "live_content_bbox": bbox_dict(live_bbox),
        "full_bleed_background": full_bleed_background,
        "clean_bleed_elements": clean_bleed_elements,
        "text_width_approximate": state.text_approximate,
        "malformed_operators": state.malformed_operators,
        "unmodelled_constructs": state.unmodelled,
        "operators_seen": state.operations,
    }

    issues: list = []
    common = {"rule_basis": rule_basis, "rtl": rtl,
              "source_url": detail["source_url"],
              "source_checked": detail["source_checked"],
              "gutter_side": gutter_side, "trim_source": trim_source}
    if status == "unreadable":
        issues.append((
            "content_geometry_unreadable", "warning",
            "Content stream could not be parsed, so content position "
            "near trim/gutter was not measured on this page.",
            dict(common)))
    if status == "resource_limit":
        issues.append((
            "content_geometry_resource_limit", "warning",
            "Content-geometry budget exhausted on this page; measured "
            "elements are partial and the page may contain more content "
            "near trim/gutter than reported.",
            {**common, "operators_seen": state.operations,
             "elements_measured": len(state.elements)}))

    def worst(entries: list, key: str = "distance_mm") -> list:
        return sorted(entries, key=lambda e: e.get(key, 0))[:10]

    if violations["crosses"]:
        entries = violations["crosses"]
        severity = "error" if text_crosses else "warning"
        kinds = sorted({e["kind"] for e in entries})
        edges = sorted({edge for e in entries for edge in e["edges"]})
        issues.append((
            "content_crosses_trim", severity,
            "%d %s element(s) cross the trim edge (%s) without reaching "
            "the %.1f mm bleed edge; content may be cut off or leave a "
            "white border after trimming.%s"
            % (len(entries), "/".join(kinds), ", ".join(edges),
               to_mm(bleed_pt),
               " Text may not bleed (KDP rule)." if text_crosses
               and rule_basis == "kdp" else ""),
            {**common, "count": len(entries), "edges": edges,
             "elements": entries[:10]}))
    if violations["gutter"]:
        entries = worst(violations["gutter"])
        nearest = entries[0]
        issues.append((
            "content_in_gutter_margin", "warning",
            "Content is %.1f mm from the gutter (%s) trim edge on this "
            "page, inside the %.1f mm gutter margin; it may be hard to "
            "read near the spine.%s"
            % (nearest["distance_mm"], gutter_side,
               nearest["required_mm"],
               " (KDP rule; measurement approximate.)"
               if rule_basis == "kdp" else
               " (IngramSpark recommended margin; measurement "
               "approximate.)" if rule_basis == "ingramspark"
               else " (heuristic margin.)"),
            {**common, "count": len(violations["gutter"]),
             "nearest_mm": nearest["distance_mm"],
             "required_mm": nearest["required_mm"],
             "elements": entries}))
    if violations["too_close"]:
        entries = worst(violations["too_close"])
        nearest = entries[0]
        issues.append((
            "content_too_close_to_trim", "warning",
            "Content is %.1f mm from the %s trim edge on this page, "
            "inside the %.1f mm safe margin; it may be cut off during "
            "manufacturing.%s"
            % (nearest["distance_mm"], nearest["edge"],
               nearest["required_mm"],
               " (KDP rule; measurement approximate.)"
               if rule_basis == "kdp" else
               " (IngramSpark recommended margin; measurement "
               "approximate.)" if rule_basis == "ingramspark"
               else " (heuristic margin.)"),
            {**common, "count": len(violations["too_close"]),
             "nearest_mm": nearest["distance_mm"],
             "required_mm": nearest["required_mm"],
             "elements": entries}))
    return detail, issues
