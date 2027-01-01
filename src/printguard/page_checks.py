"""Page-level checks (v0.5.0): crop marks, white borders, blank pages,
single-sided coloring pattern.

Rule basis, verified 2027-01-01 against Amazon KDP's official help
("Save Your Manuscript File",
https://kdp.amazon.com/en_US/help/topic/G202145060 and "Fix Paperback
and Hardcover Formatting Issues",
https://kdp.amazon.com/en_US/help/topic/G201834260/):

- Crop/trim/printer's marks: "Submitted files should not contain crop
  marks, trim marks, ... Printer's marks should be disabled."
- Blank pages: "no more than 4 consecutive blank pages at the
  beginning or middle of a manuscript file, and/or 10 consecutive
  blank pages at the end."
- White border: content meant to reach the page edge must extend
  0.125 in past the trim line on the top, bottom and outside edges;
  this prevents a white border after trimming (also "Set Trim Size,
  Bleed, and Margins",
  https://kdp.amazon.com/en_US/help/topic/GVBQ3CMEQW3W2VL6).

Detection itself is heuristic (bounding boxes, not a renderer; see
geometry.py and docs/limitations.md), so findings are warnings except
blank-run violations and strong crop-mark evidence on the KDP profile.
The page-size pattern trim + 0.5 in in both dimensions (a common
"crop marks + bleed" export, e.g. Canva PDF Print with crop marks and
bleed on, which adds about 0.25 in on every side) is a heuristic
labelled as such, never a provider rule. Single-sided coloring
(alternating art page / blank verso so markers do not bleed through)
is a production recommendation, not a KDP rule, and is opt-in.

IngramSpark (verified 2027-01-01, Interior File Creation,
https://help.ingramspark.com/hc/en-us/articles/35306907207821-Interior-File-Creation):
no crop, registration or printer marks; bleed 0.125 in past trim
except the bind side. Its blank-page guidance is only that the final
page should be blank -- the KDP 4/10 consecutive-blank limits are
not IngramSpark rules and are not applied as such. KDP hardcover:
crop-mark prohibition follows the paperback-and-hardcover fixing
page above; blank limits are manuscript guidance applied as a
warning (not separately verified for hardcover).
"""

from __future__ import annotations

import math
from typing import Any, Optional

from . import geometry as geometry_mod

POINTS_PER_INCH = 72.0
MM_PER_INCH = 25.4

KDP_MANUSCRIPT_SOURCE_URL = (
    "https://kdp.amazon.com/en_US/help/topic/G202145060")
KDP_FIXES_SOURCE_URL = "https://kdp.amazon.com/en_US/help/topic/G201834260/"
KDP_BLEED_SOURCE_URL = (
    "https://kdp.amazon.com/en_US/help/topic/GVBQ3CMEQW3W2VL6")
SOURCE_CHECKED = "2027-01-01"

# Verified KDP blank-page limits (see module docstring).
MAX_BLANK_BEGINNING_OR_MIDDLE = 4
MAX_BLANK_END = 10

# Heuristic detection thresholds (physical points unless noted).
_CROP_MIN_LENGTH_PT = 5.0
_CROP_MAX_LENGTH_PT = 60.0        # ~0.83 in; marks are short
_CROP_MAX_LINE_WIDTH_PT = 2.5
_CROP_CORNER_ZONE_PT = 54.0       # segment centre within 0.75 in of a corner
_CROP_ALIGN_PT = 18.0             # aligned with a trim edge within 0.25 in
_TINY_AREA_FRACTION = 0.001       # 0.1% of trim area: folio-only pages
_TINY_MAX_DIM_PT = 54.0           # ...and no element over 0.75 in
_WHITE_MIN_GAP_MM = 1.5
_WHITE_MAX_GAP_MM = 30.0


def _mm(pt: float) -> float:
    return round(pt / POINTS_PER_INCH * MM_PER_INCH, 2)


def _visible(element: Any) -> bool:
    return (not element.invisible and not element.whitespace_only
            and not element.painted_white)


def _intersect_area(bbox: tuple, box: tuple) -> float:
    w = min(bbox[2], box[2]) - max(bbox[0], box[0])
    h = min(bbox[3], box[3]) - max(bbox[1], box[1])
    return max(0.0, w) * max(0.0, h)


def _union(bboxes: list) -> Optional[tuple]:
    if not bboxes:
        return None
    return (min(b[0] for b in bboxes), min(b[1] for b in bboxes),
            max(b[2] for b in bboxes), max(b[3] for b in bboxes))


def _crop_candidates(elements: list, trim_box: tuple,
                     user_unit: float) -> list:
    """Thin axis-aligned segments outside trim, paired near corners."""
    corners = {
        "bottom_left": (trim_box[0], trim_box[1]),
        "bottom_right": (trim_box[2], trim_box[1]),
        "top_left": (trim_box[0], trim_box[3]),
        "top_right": (trim_box[2], trim_box[3]),
    }
    found = []
    for element in elements:
        if element.kind != "path" or element.painted_white:
            continue
        bbox_w = (element.bbox[2] - element.bbox[0]) * user_unit
        bbox_h = (element.bbox[3] - element.bbox[1]) * user_unit
        thin = (element.line_width_pt * user_unit
                <= _CROP_MAX_LINE_WIDTH_PT
                or min(bbox_w, bbox_h) <= 3.0)
        if not thin:
            continue
        for x1, y1, x2, y2 in element.segments:
            dx = abs(x2 - x1) * user_unit
            dy = abs(y2 - y1) * user_unit
            length = math.hypot(dx, dy)
            if not (_CROP_MIN_LENGTH_PT <= length
                    <= _CROP_MAX_LENGTH_PT):
                continue
            horizontal = dy <= 1.5 and dx >= _CROP_MIN_LENGTH_PT
            vertical = dx <= 1.5 and dy >= _CROP_MIN_LENGTH_PT
            if not (horizontal or vertical):
                continue
            # Mostly outside the trim: the part of the segment lying
            # strictly inside the trim box must be negligible. A mark
            # on the trim-edge extension (y == trim edge, x outside)
            # has zero interior overlap, as intended.
            seg_box = (min(x1, x2), min(y1, y2),
                       max(x1, x2), max(y1, y2))
            inside_w = (min(seg_box[2], trim_box[2])
                        - max(seg_box[0], trim_box[0])) * user_unit
            inside_h = (min(seg_box[3], trim_box[3])
                        - max(seg_box[1], trim_box[1])) * user_unit
            if horizontal and inside_w > 2.0 and inside_h > 0.5:
                continue
            if vertical and inside_h > 2.0 and inside_w > 0.5:
                continue
            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            best = None
            for name, (kx, ky) in corners.items():
                dist = max(abs(cx - kx), abs(cy - ky)) * user_unit
                if dist > _CROP_CORNER_ZONE_PT:
                    continue
                aligned = (
                    (horizontal
                     and abs(cy - ky) * user_unit <= _CROP_ALIGN_PT)
                    or (vertical
                        and abs(cx - kx) * user_unit <= _CROP_ALIGN_PT))
                if aligned and (best is None or dist < best[1]):
                    best = (name, dist)
            if best is not None:
                found.append({
                    "corner": best[0],
                    "orientation": "horizontal" if horizontal
                    else "vertical",
                    "length_mm": _mm(length),
                    "x0_pt": round(min(x1, x2), 2),
                    "y0_pt": round(min(y1, y2), 2),
                    "x1_pt": round(max(x1, x2), 2),
                    "y1_pt": round(max(y1, y2), 2),
                })
    return found


def analyze_page(page_no: int, elements: list, status: str, *,
                 trim_box: tuple, extent_box: tuple, rotation: int,
                 user_unit: float, bleed_in: float, bleed_edges: set,
                 crop_check: bool, white_check: bool,
                 assumed_trim_box: Optional[tuple] = None) -> dict:
    """Per-page detail for crop marks / white border / blank / art."""
    crop_trim = assumed_trim_box or trim_box
    candidates = (_crop_candidates(elements, crop_trim, user_unit)
                  if crop_check else [])
    crop_corners = sorted({c["corner"] for c in candidates})
    crop_detected = len(crop_corners) >= 2 or len(candidates) >= 4

    trim_area = max(1.0, (trim_box[2] - trim_box[0])
                    * (trim_box[3] - trim_box[1]))
    visible = [e for e in elements if _visible(e)]
    # Content counts toward the printed page only where it intersects
    # the trim; crop marks and other outside-trim paint do not make a
    # page non-blank.
    inside = [e for e in visible
              if _intersect_area(e.bbox, trim_box) > 0]
    inside_area = sum(_intersect_area(e.bbox, trim_box) for e in inside)
    max_dim_pt = max(
        [max(e.bbox[2] - e.bbox[0], e.bbox[3] - e.bbox[1]) * user_unit
         for e in inside] or [0.0])
    if status != "ok":
        blank, blank_reason = None, "unmeasured_" + status
    elif not inside:
        blank, blank_reason = True, "no_visible_content"
    elif (inside_area / trim_area < _TINY_AREA_FRACTION
          and max_dim_pt <= _TINY_MAX_DIM_PT):
        blank, blank_reason = True, "tiny_content_only"
    else:
        blank, blank_reason = False, None

    detail: dict[str, Any] = {
        "status": status,
        "blank": blank,
        "blank_reason": blank_reason,
        "art": (not blank) if blank is not None else None,
        "visible_elements": len(visible),
        "invisible_elements": sum(1 for e in elements if e.invisible),
        "whitespace_only_elements": sum(
            1 for e in elements if e.whitespace_only),
        "white_painted_elements": sum(
            1 for e in elements if e.painted_white),
        "content_area_fraction": round(inside_area / trim_area, 6),
        "crop_marks": {
            "checked": crop_check,
            "detected": crop_detected,
            "corners": crop_corners,
            "candidate_count": len(candidates),
            "candidates": candidates[:16],
            "trim_assumed_centered": assumed_trim_box is not None,
        },
        "white_border": {"checked": white_check and bleed_in > 0,
                         "suspected": False},
    }
    if detail["invisible_elements"] or detail["whitespace_only_elements"]:
        detail["blank_note"] = (
            "Invisible/whitespace-only elements do not make the page "
            "non-blank here; KDP also says files should not contain "
            "invisible objects (verified %s, %s)."
            % (SOURCE_CHECKED, KDP_MANUSCRIPT_SOURCE_URL))

    if white_check and bleed_in > 0 and status == "ok" and inside:
        art = [e for e in inside if e.kind != "text"]
        art_union = _union([e.bbox for e in art])
        trim_w = trim_box[2] - trim_box[0]
        trim_h = trim_box[3] - trim_box[1]
        largest_art = max(
            [_intersect_area(e.bbox, trim_box) for e in art] or [0.0])
        substantial = bool(art_union) and (
            largest_art / trim_area >= 0.15
            or ((art_union[2] - art_union[0]) >= 0.55 * trim_w
                and (art_union[3] - art_union[1]) >= 0.55 * trim_h))
        if substantial:
            union = _union([e.bbox for e in inside])
            bleed_pt = bleed_in * POINTS_PER_INCH / user_unit
            raw_gaps = {
                "left": (union[0] - (trim_box[0] - bleed_pt)) * user_unit,
                "bottom": (union[1] - (trim_box[1] - bleed_pt))
                * user_unit,
                "right": ((trim_box[2] + bleed_pt) - union[2])
                * user_unit,
                "top": ((trim_box[3] + bleed_pt) - union[3]) * user_unit,
            }
            edge_map = geometry_mod._EDGE_MAP.get(rotation % 360,
                                                  geometry_mod._EDGE_MAP[0])
            gaps_mm = {edge_map[e]: _mm(v) for e, v in raw_gaps.items()}
            bleed_gaps = {e: gaps_mm[e] for e in sorted(bleed_edges)
                          if e in gaps_mm}
            values = list(bleed_gaps.values())
            suspected = bool(values) and all(
                _WHITE_MIN_GAP_MM < v < _WHITE_MAX_GAP_MM for v in values)
            if suspected:
                spread = max(values) - min(values)
                suspected = spread <= max(4.0, 0.6 * min(values))
            detail["white_border"] = {
                "checked": True,
                "suspected": suspected,
                "gap_to_bleed_edge_mm": gaps_mm,
                "bleed_edges": sorted(bleed_edges),
                "substantial_art": True,
            }
    return detail


def _runs(blank_pages: list, page_count: int) -> list:
    runs = []
    for page in blank_pages:
        if runs and page == runs[-1]["end"] + 1:
            runs[-1]["end"] = page
            runs[-1]["length"] += 1
        else:
            runs.append({"start": page, "end": page, "length": 1})
    for run in runs:
        if run["end"] >= page_count:
            run["position"] = "end"
            run["limit"] = MAX_BLANK_END
        elif run["start"] == 1:
            run["position"] = "beginning"
            run["limit"] = MAX_BLANK_BEGINNING_OR_MIDDLE
        else:
            run["position"] = "middle"
            run["limit"] = MAX_BLANK_BEGINNING_OR_MIDDLE
        run["exceeds_limit"] = run["length"] > run["limit"]
    return runs


def finalize(details: list, page_count: int, *, provider: Optional[str],
             crop_check: bool, blank_check: bool, white_check: bool,
             single_sided: bool, single_sided_start: int,
             dimension_pages: list) -> tuple:
    """Aggregate per-page details into (summary dict, issue tuples).

    Issue tuples are (code, severity, message, page_or_None, details).
    ``details`` is indexed by page-1; None means the page could not be
    measured (e.g. missing MediaBox).
    """
    is_kdp = provider == "kdp-interior"
    is_kdp_hardcover = provider == "kdp-hardcover"
    is_ingram = provider == "ingramspark"
    # Crop marks are prohibited by all three interior providers;
    # blank-run limits are a verified KDP paperback rule only.
    crop_prohibited = is_kdp or is_kdp_hardcover or is_ingram
    issues: list = []
    measured = [(i + 1, d) for i, d in enumerate(details) if d is not None]
    blank_pages = [n for n, d in measured if d["blank"] is True]
    unmeasured = [n for n, d in measured if d["blank"] is None]
    runs = _runs(blank_pages, page_count) if blank_check else []

    summary: dict[str, Any] = {
        "enabled": True,
        "crop_mark_check": crop_check,
        "blank_page_check": blank_check,
        "white_border_check": white_check,
        "single_sided": single_sided,
        "source_url": ("https://help.ingramspark.com/hc/en-us/"
                       "articles/35306907207821-Interior-File-Creation"
                       if is_ingram else KDP_MANUSCRIPT_SOURCE_URL),
        "source_checked": SOURCE_CHECKED,
        "blank_pages": blank_pages if blank_check else [],
        "blank_runs": runs,
        "max_consecutive_blank": max(
            [r["length"] for r in runs] or [0]),
        "blank_limits": {
            "beginning_or_middle": MAX_BLANK_BEGINNING_OR_MIDDLE,
            "end": MAX_BLANK_END,
            "basis": "kdp_rule_verified" if is_kdp else
            "kdp_rule_not_applied_to_ingramspark" if is_ingram else
            "kdp_rule_applied_as_warning",
        },
        "unmeasured_pages": unmeasured,
    }

    if crop_check:
        detected = [(n, d) for n, d in measured
                    if d["crop_marks"]["detected"]]
        summary["crop_mark_pages"] = [n for n, _d in detected]
        if detected:
            strong = any(len(d["crop_marks"]["corners"]) >= 3
                         for _n, d in detected)
            severity = ("error" if (crop_prohibited and strong)
                        else "warning")
            crop_source = (
                "https://help.ingramspark.com/hc/en-us/articles/"
                "35306907207821-Interior-File-Creation" if is_ingram
                else KDP_MANUSCRIPT_SOURCE_URL)
            crop_rule = (
                "IngramSpark files must not include crop, "
                "registration or printer marks" if is_ingram else
                "KDP files should not contain crop marks, trim "
                "marks or printer's marks")
            issues.append((
                "crop_marks_detected", severity,
                "Probable crop/trim marks (thin line segments outside "
                "the trim at page corners) on %d page(s): %s. %s "
                "(verified %s, %s); disable printer's marks and "
                "re-export at trim + bleed size."
                % (len(detected),
                   ", ".join(str(n) for n, _d in detected[:20]),
                   crop_rule, SOURCE_CHECKED, crop_source),
                detected[0][0],
                {"pages": [n for n, _d in detected],
                 "corners_by_page": {
                     str(n): d["crop_marks"]["corners"]
                     for n, d in detected},
                 "rule_basis": "ingramspark_rule_verified"
                 if is_ingram else "kdp_rule_verified"
                 if crop_prohibited else
                 "kdp_rule_applied_as_warning",
                 "detection": "heuristic_segment_geometry",
                 "source_url": crop_source,
                 "source_checked": SOURCE_CHECKED}))
        summary["crop_mark_dimension_pages"] = [
            d["page"] for d in dimension_pages]
        if dimension_pages:
            first = dimension_pages[0]
            issues.append((
                "crop_marks_suspected_dimension", "warning",
                "Page size %.3f x %.3f in is trim + 0.5 in in both "
                "dimensions on %d page(s) (%s) -- the pattern of a "
                "'crop marks + bleed' export (about 0.25 in added on "
                "every side, e.g. Canva PDF Print with crop marks and "
                "bleed). Heuristic, not a provider rule: re-export "
                "without crop marks at trim + bleed size (3-edge "
                "interior bleed: trim + 0.125 in width, + 0.25 in "
                "height)."
                % (first["width_in"], first["height_in"],
                   len(dimension_pages),
                   ", ".join(str(d["page"])
                             for d in dimension_pages[:20])),
                first["page"],
                {"pages": dimension_pages,
                 "rule_basis": "heuristic",
                 "source_url": KDP_MANUSCRIPT_SOURCE_URL,
                 "source_checked": SOURCE_CHECKED}))

    if white_check:
        suspected = [(n, d) for n, d in measured
                     if d["white_border"].get("suspected")]
        summary["white_border_pages"] = [n for n, _d in suspected]
        if suspected:
            issues.append((
                "white_border_suspected", "warning",
                "Substantial artwork stops short of every bleed edge "
                "with a near-uniform white frame on %d page(s): %s. "
                "If the art is meant to reach the page edge, extend "
                "it 0.125 in past the trim line or a white border "
                "will show after trimming (%s bleed rule verified "
                "%s, %s). Ignore if the white frame is intentional "
                "design."
                % (len(suspected),
                   ", ".join(str(n) for n, _d in suspected[:20]),
                   "IngramSpark" if is_ingram else "KDP",
                   SOURCE_CHECKED,
                   "https://help.ingramspark.com/hc/en-us/articles/"
                   "35306907207821-Interior-File-Creation"
                   if is_ingram else KDP_BLEED_SOURCE_URL),
                suspected[0][0],
                {"pages": [n for n, _d in suspected],
                 "gap_to_bleed_edge_mm_by_page": {
                     str(n): d["white_border"]["gap_to_bleed_edge_mm"]
                     for n, d in suspected},
                 "rule_basis": "ingramspark_bleed_rule_heuristic_"
                 "detection" if is_ingram
                 else "kdp_bleed_rule_heuristic_detection",
                 "source_url": "https://help.ingramspark.com/hc/"
                 "en-us/articles/35306907207821-Interior-File-"
                 "Creation" if is_ingram else KDP_BLEED_SOURCE_URL,
                 "source_checked": SOURCE_CHECKED}))

    if blank_check:
        for run in runs:
            if run["exceeds_limit"]:
                issues.append((
                    "too_many_consecutive_blank_pages",
                    "error" if is_kdp else "warning",
                    "%d consecutive blank pages at the %s of the file "
                    "(pages %d-%d), above the limit of %d. KDP allows "
                    "no more than 4 consecutive blank pages at the "
                    "beginning or middle and 10 at the end (verified "
                    "%s, %s); remove the extra blank pages."
                    % (run["length"], run["position"], run["start"],
                       run["end"], run["limit"], SOURCE_CHECKED,
                       KDP_MANUSCRIPT_SOURCE_URL),
                    run["start"],
                    {"run": run, "blank_pages": blank_pages,
                     "rule_basis": "kdp_rule_verified" if is_kdp else
                     "kdp_rule_applied_as_warning",
                     "source_url": KDP_MANUSCRIPT_SOURCE_URL,
                     "source_checked": SOURCE_CHECKED}))
        if blank_pages:
            issues.append((
                "blank_pages_summary", "info",
                "%d blank page(s) detected (%s); longest run %d "
                "(limits: 4 at beginning/middle, 10 at end)."
                % (len(blank_pages),
                   ", ".join(str(n) for n in blank_pages[:30]),
                   summary["max_consecutive_blank"]),
                None,
                {"blank_pages": blank_pages, "runs": runs,
                 "unmeasured_pages": unmeasured,
                 "source_url": KDP_MANUSCRIPT_SOURCE_URL,
                 "source_checked": SOURCE_CHECKED}))

    if single_sided:
        art = {n: bool(d["art"]) for n, d in measured
               if d["art"] is not None}
        breaks = []
        leaf = single_sided_start
        # Leaves are (odd, odd+1) in left-to-right books; if the start
        # page is even, pair it with the following odd page instead.
        while leaf + 1 <= page_count:
            if art.get(leaf) and art.get(leaf + 1):
                breaks.append({"leaf_pages": [leaf, leaf + 1]})
            leaf += 2
        art_pages = sorted(n for n, v in art.items() if v
                           and n >= single_sided_start)
        summary["single_sided_pattern"] = {
            "start_page": single_sided_start,
            "art_pages": art_pages,
            "breaks": breaks,
            "rule_basis": "heuristic_recommendation_not_kdp_rule",
        }
        if breaks:
            issues.append((
                "single_sided_pattern_break", "warning",
                "Single-sided coloring pattern broken: art on both "
                "sides of %d leaf/leaves (%s), so markers may bleed "
                "through onto the next design. Insert a blank verso "
                "after each art page. (Production recommendation, "
                "not a KDP rule.)"
                % (len(breaks), ", ".join(
                    "%d-%d" % tuple(b["leaf_pages"]) for b in breaks[:20])),
                breaks[0]["leaf_pages"][0],
                {"breaks": breaks, "art_pages": art_pages,
                 "start_page": single_sided_start,
                 "rule_basis":
                 "heuristic_recommendation_not_kdp_rule"}))
        elif len(art_pages) >= 2:
            issues.append((
                "single_sided_pattern_ok", "info",
                "Single-sided coloring pattern holds from page %d: "
                "%d art page(s), no leaf has art on both sides. "
                "(Production recommendation, not a KDP rule.)"
                % (single_sided_start, len(art_pages)),
                None,
                {"art_pages": art_pages,
                 "start_page": single_sided_start,
                 "rule_basis":
                 "heuristic_recommendation_not_kdp_rule"}))
        else:
            issues.append((
                "single_sided_pattern_unconfirmed", "info",
                "Single-sided coloring pattern could not be confirmed "
                "from page %d (fewer than two art pages measured). "
                "(Production recommendation, not a KDP rule.)"
                % single_sided_start,
                None,
                {"art_pages": art_pages,
                 "start_page": single_sided_start,
                 "rule_basis":
                 "heuristic_recommendation_not_kdp_rule"}))
    return summary, issues
