"""Amazon KDP paperback and hardcover rules, documented with source and check date.

Rules encoded here were verified against KDP's official help pages on
2027-01-01. KDP changes its specifications from time to time; this module
reports what the rules said on the check date and never guarantees
acceptance. Always confirm with KDP's own cover calculator / Print
Previewer before publishing.

Sources (official KDP help):
- Set Trim Size, Bleed, and Margins:
  https://kdp.amazon.com/en_US/help/topic/GVBQ3CMEQW3W2VL6
- Save Your Manuscript File (page count rounding, spine text >= 79 pages,
  0.0625 in spine-text clearance, 300 DPI):
  https://kdp.amazon.com/en_US/help/topic/G202145060
- Cover Calculator:
  https://kdp.amazon.com/cover-calculator/
- Fix Paperback and Hardcover Formatting Issues (content outside the
  margins / extending into the gutter is an error; text may not bleed
  and must appear within the margins, including invisible characters
  and spaces; left-to-right pagination: odd numbers on right pages,
  even numbers on left pages):
  https://kdp.amazon.com/en_US/help/topic/G201834260/

Page-check rules verified 2027-01-01 on "Save Your Manuscript File"
(G202145060) and "Fix Paperback and Hardcover Formatting Issues"
(G201834260): submitted files should not contain crop marks, trim
marks or printer's marks (disable printer's marks); no more than 4
consecutive blank pages at the beginning or middle of a manuscript
file and/or 10 consecutive blank pages at the end; bleed content
extends 0.125 in past the trim line on top/bottom/outside to prevent
a white border after trimming. See page_checks.py.
Color / small-text / thin-line rules verified 2027-01-01:
- Create a Paperback Cover
  (https://kdp.amazon.com/en_US/help/topic/G201953020): cover images
  should be in CMYK color; KDP does not recommend including color
  profiles (they are automatically removed before publishing), spot
  colors are not compatible with its print-on-demand model (convert
  to CMYK), multiple color spaces in one file are not recommended
  (color variance), flatten all transparencies, cover text at least
  7-point. No specific ICC/CMYK profile is named, and no rich-black
  formula is published there (a site search for "rich black" on
  kdp.amazon.com returned no official page on 2027-01-01), so
  PrintGuard does not present any rich-black recipe as a KDP rule.
- Save Your Manuscript File (G202145060): flatten transparent
  objects and layers; lines (chart/table/graphic) minimum thickness
  0.75 point or 0.01 in; text at least 7-point (manual review);
  grayscale fill minimum 10% recommended for black-ink books;
  PDF/X-1a preferred. That page states no explicit RGB-vs-CMYK rule
  for interior content, so interior RGB is reported as information,
  not as a KDP violation.
- Paperback Fonts (G202145450): "we require a minimum font size of
  7 points."
Content-geometry rules re-verified 2027-01-01 on the two help pages
above: bleed objects must extend 0.125 in past the trim line on the
top, bottom, and outside edges; top/bottom/outside margins are at
least 0.25 in without bleed and 0.375 in with bleed; the inside
(gutter) margin follows GUTTER_TABLE below.
Arabic / RTL language support verified 2027-01-01:
- Book Supported Languages (G200673300): Arabic is "(eBook only)";
  eBook-only content cannot be converted into a paperback; standard
  color distribution for RTL paperbacks is limited to Amazon.co.jp.
- Arabic (GUQT4C8J6RR6V8TY): "Paperback publishing for the Arabic
  language isn't currently available." Arabic eBooks must be set
  right-to-left and reflowable; review in Kindle Previewer.
- Save Your Manuscript File (G202145060): RTL paperback printing
  only in Hebrew, Yiddish and Japanese (standard color option not
  available for those languages); embed all fonts, fully rather
  than subsets recommended.
- Fix Formatting Issues (G201834260): RTL books have odd page
  numbers on left pages, even on right (gutter reversed vs LTR).
See rtl_checks.py; kdp-paperback-rtl is therefore a Hebrew/Yiddish/
Japanese profile, not an Arabic paperback route.
Paper thickness factors (inches per page) are the values KDP publishes in
its paperback cover / submission guidance, cross-checked 2027-01-01.

Hardcover rules verified 2027-01-01:
- Hardcover (https://kdp.amazon.com/en_US/help/topic/GAVW3FZZAKA2KY3B):
  case laminate only (no dust jacket); five available trim sizes;
  minimum and maximum page count 75-550 pages; same print options as
  paperback otherwise; if a manuscript fits both formats' trim/page
  requirements the same interior measurements can be uploaded for
  both; cover requirements/measurements differ from paperback;
  hardcover RTL publishing for Hebrew and Yiddish isn't currently
  available; hardcover isn't available for Amazon.co.jp or Expanded
  Distribution. The official trim table lists five sizes, encoded
  as HARDCOVER_TRIMS. Set --trim and confirm the configuration in KDP.
- Set Trim Size, Bleed, and Margins (GVBQ3CMEQW3W2VL6, above): bleed
  0.125 in on top/bottom/outside, page = trim + 0.125 in width and
  + 0.25 in height; outside margins 0.25 in without bleed / 0.375 in
  with bleed; gutter table by page count (same table; hardcover's
  75-550 range falls inside it). No separate hardcover gutter table
  was published on the pages checked.
- Create a Hardcover Cover
  (https://kdp.amazon.com/help?topicId=GDTKFJPNQCBTMRV6): single PDF
  with back, spine and front as one image; cover sized with wrap;
  images extend 0.51 in past the edge of the front cover (wrap glued
  inside); text/images 0.635 in from the edge of the book; 0.4 in
  spine hinge with no text/barcode; own barcode 300 DPI, 2 x 1.2 in,
  at least 0.76 in from the bottom and 0.25 in from the spine hinge
  (otherwise KDP places one in a 2 x 1.2 in white box lower-right of
  the back cover); file size recommended <= 40 MB, files larger than
  650 MB won't convert; flatten transparencies, embed fonts, remove
  crop marks/color bars/template text, minimum 300 DPI, remove file
  security. Exact cover dimensions come from KDP's cover calculator
  and template generator -- no hardcover spine factor or total-size
  formula is published on that page, so PrintGuard does not compute
  a hardcover cover size or spine width.
"""

from __future__ import annotations

import math
from typing import Optional

KDP_SOURCE_URL = "https://kdp.amazon.com/en_US/help/topic/GVBQ3CMEQW3W2VL6"
KDP_FIXES_SOURCE_URL = "https://kdp.amazon.com/en_US/help/topic/G201834260/"
KDP_MANUSCRIPT_SOURCE_URL = (
    "https://kdp.amazon.com/en_US/help/topic/G202145060")
MAX_BLANK_BEGINNING_OR_MIDDLE = 4
MAX_BLANK_END = 10
KDP_SOURCE_CHECKED = "2027-01-01"

KDP_COVER_SOURCE_URL = (
    "https://kdp.amazon.com/en_US/help/topic/G201953020")
KDP_FONTS_SOURCE_URL = (
    "https://kdp.amazon.com/en_US/help/topic/G202145450")
KDP_LANGUAGES_SOURCE_URL = (
    "https://kdp.amazon.com/en_US/help/topic/G200673300")
KDP_ARABIC_SOURCE_URL = (
    "https://kdp.amazon.com/en_US/help/topic/GUQT4C8J6RR6V8TY")
# RTL paperback printing languages (verified 2027-01-01); Arabic is
# eBook only and has no KDP paperback route.
KDP_RTL_PAPERBACK_LANGUAGES = ("Hebrew", "Yiddish", "Japanese")

BLEED_IN = 0.125
# Verified 2027-01-01 (see module docstring): minimum font size and
# minimum line thickness for KDP paperback interior and cover text.
MIN_FONT_PT = 7.0
MIN_LINE_PT = 0.75
MIN_PAGES = 24
# Hardcover (verified 2027-01-01, see module docstring).
HARDCOVER_MIN_PAGES = 75
HARDCOVER_MAX_PAGES = 550
# Official KDP trim table (GVBQ3CMEQW3W2VL6), checked 2027-01-01.
HARDCOVER_TRIMS = ((5.5, 8.5), (6.0, 9.0), (6.14, 9.21),
                  (7.0, 10.0), (8.25, 11.0))
HARDCOVER_TRIM_SIZE_COUNT = len(HARDCOVER_TRIMS)
HARDCOVER_WRAP_IN = 0.51
HARDCOVER_TEXT_FROM_EDGE_IN = 0.635
HARDCOVER_HINGE_IN = 0.4
HARDCOVER_BARCODE_IN = (2.0, 1.2)
HARDCOVER_RECOMMENDED_MAX_FILE_MB = 40
HARDCOVER_MAX_FILE_MB = 650
KDP_HARDCOVER_SOURCE_URL = (
    "https://kdp.amazon.com/en_US/help/topic/GAVW3FZZAKA2KY3B")
KDP_HARDCOVER_COVER_SOURCE_URL = (
    "https://kdp.amazon.com/help?topicId=GDTKFJPNQCBTMRV6")
SPINE_TEXT_MIN_PAGES = 80  # final printed count: more than 79
SPINE_TEXT_CLEARANCE_IN = 0.0625

# (max_pages_in_band, inside/gutter margin in inches)
GUTTER_TABLE = (
    (150, 0.375),
    (300, 0.5),
    (500, 0.625),
    (700, 0.75),
    (828, 0.875),
)

# Inches of spine thickness per page, by interior paper/ink.
PAPER_FACTORS = {
    "white": 0.002252,            # black ink, white paper
    "cream": 0.0025,              # black ink, cream paper
    "groundwood": 0.00235,        # black ink, groundwood paper
    "standard-color": 0.002252,   # standard color, white paper
    "premium-color": 0.002347,    # premium color, white paper
}


# Published paperback limits on kdp.amazon.com; custom and regional trim
# sizes may differ. Do not infer a provider-specific limit for unknown trim.
# Tuple order: white, cream, groundwood, standard-color, premium-color.
_PAPER_ORDER = tuple(PAPER_FACTORS)
_GLOBAL_MAX = (828, 776, 812, 600, 828)
_TRIM_MAX_OVERRIDES = {
    (8.25, 6.0): (800, 750, 784, 600, 800),
    (8.25, 8.25): (800, 750, 784, 600, 800),
    (8.5, 8.5): (590, 550, 578, 600, 590),
    (8.5, 11.0): (590, 550, 578, 600, 590),
    (8.27, 11.69): (780, 730, 764, None, 590),
}
_STANDARD_TRIMS = (
    (5.0, 8.0), (5.06, 7.81), (5.25, 8.0), (5.5, 8.5),
    (6.0, 9.0), (6.14, 9.21), (6.69, 9.61), (7.0, 10.0),
    (7.44, 9.69), (7.5, 9.25), (8.0, 10.0),
)


def _positive_dimensions(width: float, height: float) -> None:
    for value in (width, height):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("dimensions must be finite positive numbers")
        if not math.isfinite(value) or value <= 0:
            raise ValueError("dimensions must be finite positive numbers")


def paperback_page_limits(paper: str, trim: Optional[tuple[float, float]] = None
                          ) -> tuple[int, Optional[int], bool]:
    """Return min, max (None if unavailable), and whether trim is verified.

    Match the published inch sizes to within 0.005 in for rounded metric
    input. Unknown trim sizes receive only global paper bounds, not a
    claim of provider acceptance. Table is for kdp.amazon.com, not Japan.
    """
    if paper not in PAPER_FACTORS:
        raise ValueError(
            f"unknown paper '{paper}' (known: {', '.join(sorted(PAPER_FACTORS))})")
    idx = _PAPER_ORDER.index(paper)
    minimum = 72 if paper == "standard-color" else MIN_PAGES
    if trim is not None:
        _positive_dimensions(*trim)
        for size in (*_STANDARD_TRIMS, *_TRIM_MAX_OVERRIDES):
            if all(abs(a - b) <= 0.005 for a, b in zip(trim, size)):
                maxima = _TRIM_MAX_OVERRIDES.get(size, _GLOBAL_MAX)
                return minimum, maxima[idx], True
    return minimum, _GLOBAL_MAX[idx], False


def printed_page_count(page_count: int, paper: str = "white",
                       trim: Optional[tuple[float, float]] = None) -> int:
    """Validate a paperback count and round up to KDP's even print count."""
    if isinstance(page_count, bool) or not isinstance(page_count, int):
        raise ValueError("page_count must be an integer")
    minimum, maximum, verified = paperback_page_limits(paper, trim)
    if maximum is None:
        raise ValueError(f"{paper} is unavailable for this KDP trim size")
    final = page_count + page_count % 2
    if page_count < minimum or final > maximum:
        basis = "for this trim/paper" if verified else "for this paper (global bounds)"
        raise ValueError(
            f"page_count must be {minimum}-{maximum} {basis}; got {page_count}")
    return final


def gutter_margin_in(page_count: int) -> Optional[float]:
    """Minimum inside (gutter) margin for a KDP paperback page count."""
    if page_count < MIN_PAGES:
        return None
    for max_pages, margin in GUTTER_TABLE:
        if page_count <= max_pages:
            return margin
    return None  # above KDP's published table (828 pages)


def outside_margin_in(with_bleed: bool) -> float:
    """Minimum top/bottom/outside margin."""
    return 0.375 if with_bleed else 0.25


def interior_page_size_in(trim_width_in: float, trim_height_in: float,
                          with_bleed: bool) -> tuple[float, float]:
    """Manuscript page size: bleed adds 0.125 in width, 0.25 in height.

    Interior bleed is on three edges only (top, bottom, outside); the
    inside/gutter edge has no bleed.
    """
    _positive_dimensions(trim_width_in, trim_height_in)
    if not with_bleed:
        return trim_width_in, trim_height_in
    return trim_width_in + BLEED_IN, trim_height_in + 2 * BLEED_IN


def infer_trim_in(page_width_in: float, page_height_in: float,
                  with_bleed: bool = True) -> tuple[float, float]:
    """Infer trim size from a bleed-inclusive interior page size."""
    _positive_dimensions(page_width_in, page_height_in)
    if not with_bleed:
        return page_width_in, page_height_in
    width, height = page_width_in - BLEED_IN, page_height_in - 2 * BLEED_IN
    _positive_dimensions(width, height)
    return width, height


def spine_width_in(page_count: int, paper: str = "white") -> float:
    """Spine width using KDP's final even count and global paper bounds."""
    final = printed_page_count(page_count, paper)
    return final * PAPER_FACTORS[paper]


def full_cover_size_in(trim_width_in: float, trim_height_in: float,
                       page_count: int, paper: str = "white") -> dict:
    """Full wraparound cover size including bleed on all outer edges."""
    _positive_dimensions(trim_width_in, trim_height_in)
    trim = (trim_width_in, trim_height_in)
    final_count = printed_page_count(page_count, paper, trim)
    minimum, maximum, verified = paperback_page_limits(paper, trim)
    spine = final_count * PAPER_FACTORS[paper]
    width = 2 * BLEED_IN + 2 * trim_width_in + spine
    height = trim_height_in + 2 * BLEED_IN
    _positive_dimensions(width, height)
    _positive_dimensions(width * 25.4, height * 25.4)
    return {
        "spine_width_in": round(spine, 4),
        "spine_width_mm": round(spine * 25.4, 2),
        "cover_width_in": round(width, 4),
        "cover_height_in": round(height, 4),
        "cover_width_mm": round(width * 25.4, 2),
        "cover_height_mm": round(height * 25.4, 2),
        "spine_text_allowed": final_count >= SPINE_TEXT_MIN_PAGES,
        "spine_text_clearance_in": SPINE_TEXT_CLEARANCE_IN,
        "paper": paper,
        "page_count": final_count,
        "requested_page_count": page_count,
        "page_count_min": minimum,
        "page_count_max": maximum,
        "page_count_limits_verified_for_trim": verified,
        "source_url": KDP_SOURCE_URL,
        "source_checked": KDP_SOURCE_CHECKED,
    }
