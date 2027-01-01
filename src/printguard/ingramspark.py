"""IngramSpark print rules, documented with source and check date.

Rules encoded here were verified against IngramSpark's official public
help pages on 2027-01-01. IngramSpark changes its specifications from
time to time; this module reports what the rules said on the check date
and never guarantees acceptance. Always confirm with IngramSpark's own
cover template generator / File Creation Guide before publishing.

Sources (official IngramSpark help):
- Interior File Creation:
  https://help.ingramspark.com/hc/en-us/articles/35306907207821-Interior-File-Creation
  Separate file from cover; single-page (1-up) format; no crop,
  registration or printer marks; all fonts embedded; final page should
  be blank (one is added if missing); margins recommended minimum
  0.5 in from final trim on all sides (including page numbers and
  non-bleeding text/art; 1/16 in printing variance allowed); bleed
  full 0.125 in past final trim except on the bind/spine side;
  B&W interior: no spot colors or ICC profiles, images grayscale;
  color interior: 300 ppi recommended, CMYK value should not exceed
  240%, no registration black (100/100/100/100), spot colors converted
  to CMYK; PDF/X-1a:2001 recommended for exporting.
- Cover File Creation:
  https://help.ingramspark.com/hc/en-us/articles/35306346735245-Cover-File-Creation
  Full spread (back, spine, front) with bleed, separate PDF from the
  interior; barcode mandatory on the back, 100% black only on a white
  box/background, leave a 1.75 x 1 in area free if IngramSpark places
  it; resolution 300 ppi; color space CMYK; bleed 0.125 in on all four
  sides except hardcover files, which require a 0.625 in wrap; type
  safety 0.25 in minimum on all sides; spine type safety 0.0625 in
  left/right for spines >= 0.35 in, 0.03125 in for smaller spines;
  text 24 pt or below 100% black only; spot colors converted to CMYK;
  paperback books below 48 pages cannot contain spine text;
  PDF/X-1a:2001 recommended. Exact cover/spine dimensions come from
  IngramSpark's free cover template generator (customised to size,
  specs and spine width) -- no spine-width formula is published on
  that page, so PrintGuard does not compute one.
- Available Trim Sizes, Bindings for Covers & Interior Papers:
  https://help.ingramspark.com/hc/en-us/articles/5341425168013-Available-Trim-Sizes-Bindings-for-Covers-Interior-Papers-for-Print-Books
  Minimum 18 pages across the listed paper/binding combinations;
  maximum depends on paper and binding (840 hardcover for several
  options, 900/1050/1200 paperback), so no single maximum is encoded.
  Spine text can be added to books with at least 48 pages.
- File Problems that Cause Printing Problems of a Book:
  https://help.ingramspark.com/hc/en-us/articles/6443532453901-File-Problems-that-Cause-Printing-Problems-of-a-Book
  Page count must be divisible by two; case-laminate templates show a
  0.5 in hinge area and a 0.625 in wrap area.

Not verified from official public pages on 2027-01-01, therefore not
encoded: a spine-width/paper-thickness formula, exact cover spread
dimensions for a given trim/page count (use the template generator),
a single maximum page count, total-ink measurement (the 240% CMYK
guidance is documented but not measured -- PrintGuard does not sum
ink coverage), and PDF/X conformance validation (PDF/X-1a:2001 is a
recommendation; PrintGuard does not validate PDF/X).
"""

from __future__ import annotations

INGRAM_INTERIOR_SOURCE_URL = (
    "https://help.ingramspark.com/hc/en-us/articles/"
    "35306907207821-Interior-File-Creation")
INGRAM_COVER_SOURCE_URL = (
    "https://help.ingramspark.com/hc/en-us/articles/"
    "35306346735245-Cover-File-Creation")
INGRAM_TRIM_SOURCE_URL = (
    "https://help.ingramspark.com/hc/en-us/articles/"
    "5341425168013-Available-Trim-Sizes-Bindings-for-Covers-"
    "Interior-Papers-for-Print-Books")
INGRAM_SOURCE_CHECKED = "2027-01-01"

BLEED_IN = 0.125
# Recommended minimum margin from final trim on all sides (interior).
MARGIN_IN = 0.5
MIN_PAGES = 18
# Paperback spine text needs at least this many pages.
SPINE_TEXT_MIN_PAGES = 48
# Cover (paperback): bleed on all four sides; hardcover wrap instead.
COVER_BLEED_IN = 0.125
HARDCOVER_WRAP_IN = 0.625
COVER_TYPE_SAFETY_IN = 0.25
BARCODE_AREA_IN = (1.75, 1.0)
