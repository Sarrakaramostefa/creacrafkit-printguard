"""Publishing profiles: built-in presets plus user JSON configuration.

Profiles describe *generic* print expectations (common trim sizes, bleed,
image resolution). They are not affiliated with, and do not guarantee
acceptance by, Amazon KDP or any other print provider. Always check the
current specifications of your chosen provider.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Optional


class ProfileError(ValueError):
    """Raised for invalid profile configuration (a usage/input error)."""


@dataclass
class Profile:
    name: str = "generic"
    description: str = "Generic checks with no fixed trim size."
    # Target trim size in inches; None means "do not enforce a trim size".
    trim_width_in: Optional[float] = None
    trim_height_in: Optional[float] = None
    # Allowed deviation from the target trim size, in inches.
    tolerance_in: float = 0.02
    # Required bleed beyond the trim box on every side, in inches.
    bleed_in: float = 0.0
    # If True, a missing BleedBox is an error; otherwise it is a warning
    # (only raised when bleed_in > 0).
    require_bleed_box: bool = False
    # Minimum effective image resolution; None disables the DPI check.
    min_image_dpi: Optional[float] = 150.0
    require_embedded_fonts: bool = True
    allow_mixed_page_sizes: bool = False
    max_file_size_mb: float = 200.0
    max_pages: int = 2000
    # Provider rules (v0.2.0; hardcover/IngramSpark v0.8.0): None,
    # "kdp-interior", "kdp-cover", "kdp-hardcover",
    # "kdp-hardcover-cover", "ingramspark" or "ingramspark-cover".
    provider: Optional[str] = None
    source_url: Optional[str] = None
    source_checked: Optional[str] = None
    min_pages: Optional[int] = None
    # Provider maximum page count (v0.8.0), distinct from max_pages
    # above, which caps how many pages are inspected. None means no
    # single verified provider maximum is encoded (e.g. IngramSpark,
    # whose maximum depends on paper/binding).
    provider_max_pages: Optional[int] = None
    require_even_pages: bool = False
    # Cover checks: interior page count, paper, spine text intent.
    page_count: Optional[int] = None
    paper: str = "white"
    spine_text: bool = False
    # Content-geometry check (v0.4.0): measure text/image/path bounding
    # boxes against trim, safe margin and gutter. On by default only for
    # kdp-paperback, whose margin rules are documented; other profiles
    # opt in (CLI --content-geometry) and get heuristic margins unless
    # safe_margin_in / gutter_margin_in are set explicitly. kdp-cover
    # stays off: cover geometry (spine, wraparound) is not interior
    # geometry and its safe-area rules are not encoded.
    content_geometry: bool = False
    safe_margin_in: Optional[float] = None
    gutter_margin_in: Optional[float] = None
    # Page checks (v0.5.0): crop marks, blank-page runs, white-border
    # frame, single-sided coloring pattern. Crop/blank/white default
    # on for kdp-paperback and coloring-book (both bleed profiles;
    # white-border only runs when bleed_in > 0). KDP blank limits
    # (4 beginning/middle, 10 end) and the crop-mark prohibition were
    # verified 2027-01-01 (see page_checks.py); single-sided is a
    # heuristic recommendation, opt-in only.
    crop_mark_check: bool = False
    blank_page_check: bool = False
    white_border_check: bool = False
    single_sided: bool = False
    single_sided_start_page: int = 1
    # Color check (v0.6.0): color-space inventory (painted vector/text
    # operators, images, named ColorSpace resources), transparency /
    # overprint / spot-color / OutputIntent reporting, plus small-text
    # and thin-line warnings. Default on for kdp-paperback, kdp-cover
    # and coloring-book. Threshold defaults (7 pt / 0.75 pt) are the
    # KDP minimums verified 2027-01-01 (see kdp.py); on non-KDP
    # profiles, or when changed, they are labelled heuristic/custom.
    # None disables that threshold.
    color_check: bool = False
    min_font_pt: Optional[float] = 7.0
    min_line_pt: Optional[float] = 0.75
    # Arabic / RTL checks (v0.7.0): rtl reverses pagination
    # expectations -- odd pages are left-hand pages with the gutter
    # on the right, even pages right-hand with the gutter on the
    # left -- which flips the content-geometry gutter side, the
    # bleed outside edge and the insufficient-bleed inside edge.
    # Arabic script detection itself always runs (see rtl_checks.py);
    # rtl additionally enables the metadata expectation and
    # page-order information. KDP verified 2027-01-01: Arabic is
    # eBook only (no Arabic paperback), RTL paperback printing is
    # supported only in Hebrew, Yiddish and Japanese.
    rtl: bool = False

    def validate(self) -> "Profile":
        if (self.trim_width_in is None) != (self.trim_height_in is None):
            raise ProfileError(
                "trim_width_in and trim_height_in must be set together"
            )
        # NaN/Infinity must be rejected explicitly: comparisons against
        # NaN are always False, so a NaN limit would silently disable the
        # check it was meant to enforce (JSON parsers accept NaN/Infinity
        # literals even though strict JSON does not).
        for label, value in (
            ("trim_width_in", self.trim_width_in),
            ("trim_height_in", self.trim_height_in),
            ("tolerance_in", self.tolerance_in),
            ("bleed_in", self.bleed_in),
            ("min_image_dpi", self.min_image_dpi),
            ("max_file_size_mb", self.max_file_size_mb),
            ("safe_margin_in", self.safe_margin_in),
            ("gutter_margin_in", self.gutter_margin_in),
            ("min_font_pt", self.min_font_pt),
            ("min_line_pt", self.min_line_pt),
        ):
            if value is not None and not math.isfinite(value):
                raise ProfileError(f"{label} must be a finite number")
        for label, value in (
            ("trim_width_in", self.trim_width_in),
            ("trim_height_in", self.trim_height_in),
            ("min_image_dpi", self.min_image_dpi),
            ("safe_margin_in", self.safe_margin_in),
            ("gutter_margin_in", self.gutter_margin_in),
            ("min_font_pt", self.min_font_pt),
            ("min_line_pt", self.min_line_pt),
        ):
            if value is not None and value <= 0:
                raise ProfileError(f"{label} must be positive")
        if self.tolerance_in < 0:
            raise ProfileError("tolerance_in must not be negative")
        if self.bleed_in < 0:
            raise ProfileError("bleed_in must not be negative")
        if self.max_file_size_mb <= 0:
            raise ProfileError("max_file_size_mb must be positive")
        if (not isinstance(self.max_pages, int)
                or isinstance(self.max_pages, bool)
                or self.max_pages <= 0):
            raise ProfileError("max_pages must be a positive integer")
        if self.provider not in (None, "kdp-interior", "kdp-cover",
                                 "kdp-hardcover", "kdp-hardcover-cover",
                                 "ingramspark", "ingramspark-cover"):
            raise ProfileError(
                "provider must be null, 'kdp-interior', 'kdp-cover', "
                "'kdp-hardcover', 'kdp-hardcover-cover', "
                "'ingramspark' or 'ingramspark-cover'")
        for label, value in (("min_pages", self.min_pages),
                             ("provider_max_pages",
                              self.provider_max_pages),
                             ("page_count", self.page_count)):
            if value is not None and (not isinstance(value, int)
                                      or isinstance(value, bool) or value <= 0):
                raise ProfileError(f"{label} must be a positive integer or null")
        for label in ("content_geometry", "crop_mark_check",
                      "blank_page_check", "white_border_check",
                      "single_sided", "color_check", "rtl"):
            if not isinstance(getattr(self, label), bool):
                raise ProfileError(f"{label} must be true or false")
        if (not isinstance(self.single_sided_start_page, int)
                or isinstance(self.single_sided_start_page, bool)
                or self.single_sided_start_page <= 0):
            raise ProfileError(
                "single_sided_start_page must be a positive integer")
        from .kdp import PAPER_FACTORS
        if self.paper not in PAPER_FACTORS:
            raise ProfileError(
                f"paper must be one of: {', '.join(sorted(PAPER_FACTORS))}")
        if self.provider == "kdp-cover" and self.page_count is not None:
            from .kdp import full_cover_size_in, printed_page_count
            try:
                if self.trim_width_in is not None:
                    full_cover_size_in(self.trim_width_in, self.trim_height_in,
                                       self.page_count, self.paper)
                else:
                    printed_page_count(self.page_count, self.paper)
            except ValueError as exc:
                raise ProfileError(str(exc)) from exc
        return self

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


BUILTIN_PROFILES: dict[str, Profile] = {
    "generic": Profile(),
    "interior-bw": Profile(
        name="interior-bw",
        description=(
            "Black-and-white book interior at a common 6 x 9 in trim, "
            "no bleed. Generic preset, not a provider guarantee."
        ),
        trim_width_in=6.0,
        trim_height_in=9.0,
        bleed_in=0.0,
        min_image_dpi=300.0,
    ),
    "coloring-book": Profile(
        name="coloring-book",
        description=(
            "Coloring / activity book interior at a common 8.5 x 11 in "
            "trim with 0.125 in bleed, crop-mark/blank-page/white-"
            "border and color checks on. Generic preset, not a "
            "provider "
            "guarantee."
        ),
        trim_width_in=8.5,
        trim_height_in=11.0,
        bleed_in=0.125,
        require_bleed_box=False,
        min_image_dpi=300.0,
        crop_mark_check=True,
        blank_page_check=True,
        white_border_check=True,
        color_check=True,
    ),
    "kdp-paperback": Profile(
        name="kdp-paperback",
        description=(
            "Amazon KDP paperback interior with bleed (0.125 in on top, "
            "bottom and outside edges), minimum 24 pages, even page "
            "count, gutter by page count, content-geometry check "
            "(text/images/paths vs trim, safe margin and gutter). "
            "Rules verified 2027-01-01 against KDP help; not a "
            "guarantee of acceptance. Set trim with --trim."
        ),
        bleed_in=0.125,
        min_image_dpi=300.0,
        provider="kdp-interior",
        source_url="https://kdp.amazon.com/en_US/help/topic/GVBQ3CMEQW3W2VL6",
        source_checked="2027-01-01",
        min_pages=24,
        require_even_pages=True,
        content_geometry=True,
        crop_mark_check=True,
        blank_page_check=True,
        white_border_check=True,
        color_check=True,
    ),
    "kdp-paperback-rtl": Profile(
        name="kdp-paperback-rtl",
        description=(
            "Amazon KDP RTL paperback interior: same rules as "
            "kdp-paperback with right-to-left pagination (odd pages "
            "left-hand, gutter on the right; even pages right-hand, "
            "gutter on the left). KDP supports RTL paperback "
            "printing only in Hebrew, Yiddish and Japanese, and "
            "Arabic paperback publishing isn't currently available "
            "(Arabic is eBook only) -- verified 2027-01-01 against "
            "KDP help; not a guarantee of acceptance. Set trim "
            "with --trim."
        ),
        bleed_in=0.125,
        min_image_dpi=300.0,
        provider="kdp-interior",
        source_url="https://kdp.amazon.com/en_US/help/topic/GVBQ3CMEQW3W2VL6",
        source_checked="2027-01-01",
        min_pages=24,
        require_even_pages=True,
        content_geometry=True,
        crop_mark_check=True,
        blank_page_check=True,
        white_border_check=True,
        color_check=True,
        rtl=True,
    ),
    "kdp-cover": Profile(
        name="kdp-cover",
        description=(
            "Amazon KDP paperback full wraparound cover with 0.125 in "
            "bleed. Pass --trim, --page-count and --paper to verify the "
            "exact cover size and spine. Rules verified 2027-01-01; "
            "not a guarantee of acceptance."
        ),
        bleed_in=0.125,
        require_bleed_box=False,
        min_image_dpi=300.0,
        provider="kdp-cover",
        source_url="https://kdp.amazon.com/cover-calculator/",
        source_checked="2027-01-01",
        color_check=True,
    ),
    "kdp-hardcover": Profile(
        name="kdp-hardcover",
        description=(
            "Amazon KDP case-laminate hardcover interior with bleed "
            "(0.125 in on top, bottom and outside edges), 75-550 "
            "pages, even page count, gutter by page count, "
            "content-geometry check. Five trim sizes exist; the "
            "exact list was not in the official page text retrieved "
            "2027-01-01, so set trim with --trim and confirm in KDP. "
            "Rules verified 2027-01-01 against KDP help; not a "
            "guarantee of acceptance."
        ),
        bleed_in=0.125,
        min_image_dpi=300.0,
        provider="kdp-hardcover",
        source_url="https://kdp.amazon.com/en_US/help/topic/GAVW3FZZAKA2KY3B",
        source_checked="2027-01-01",
        min_pages=75,
        provider_max_pages=550,
        require_even_pages=True,
        content_geometry=True,
        crop_mark_check=True,
        blank_page_check=True,
        white_border_check=True,
        color_check=True,
    ),
    "kdp-hardcover-cover": Profile(
        name="kdp-hardcover-cover",
        description=(
            "Amazon KDP case-laminate hardcover cover, verified "
            "subset only: single PDF page, 300 DPI images, embedded "
            "fonts, color inventory. KDP publishes no hardcover "
            "spine factor or total-size formula on its help pages "
            "(checked 2027-01-01) -- exact dimensions, wrap "
            "(images 0.51 in past the front-cover edge), hinge "
            "(0.4 in) and barcode placement come from KDP's cover "
            "calculator/template generator and are NOT verified "
            "here. Not a guarantee of acceptance."
        ),
        bleed_in=0.0,
        min_image_dpi=300.0,
        provider="kdp-hardcover-cover",
        source_url="https://kdp.amazon.com/help?topicId=GDTKFJPNQCBTMRV6",
        source_checked="2027-01-01",
        max_file_size_mb=650.0,
        color_check=True,
    ),
    "ingramspark": Profile(
        name="ingramspark",
        description=(
            "IngramSpark color interior with bleed (0.125 in past "
            "trim except the bind/spine side), recommended 0.5 in "
            "margins on all sides, minimum 18 pages, even page "
            "count, final page blank, embedded fonts, no crop/"
            "printer marks, CMYK expectation (spot colors convert "
            "to CMYK). Maximum pages depend on paper/binding and "
            "are not encoded. Rules verified 2027-01-01 against "
            "IngramSpark help; not a guarantee of acceptance. "
            "Set trim with --trim."
        ),
        bleed_in=0.125,
        min_image_dpi=300.0,
        provider="ingramspark",
        source_url=("https://help.ingramspark.com/hc/en-us/articles/"
                    "35306907207821-Interior-File-Creation"),
        source_checked="2027-01-01",
        min_pages=18,
        require_even_pages=True,
        content_geometry=True,
        safe_margin_in=0.5,
        gutter_margin_in=0.5,
        crop_mark_check=True,
        white_border_check=True,
        color_check=True,
        # IngramSpark publishes no 7 pt / 0.75 pt minimums on the
        # pages checked; do not present KDP thresholds as its rules.
        min_font_pt=None,
        min_line_pt=None,
    ),
    "ingramspark-cover": Profile(
        name="ingramspark-cover",
        description=(
            "IngramSpark paperback cover spread, verified subset: "
            "single PDF page, 0.125 in bleed on all four sides, "
            "CMYK, 300 ppi, spine text only at 48+ pages "
            "(--page-count --spine-text). Exact spread/spine "
            "dimensions come from IngramSpark's cover template "
            "generator -- no spine formula is published on its "
            "help pages (checked 2027-01-01), so size is NOT "
            "verified here; barcode presence/placement is not "
            "detected. Hardcover covers need a 0.625 in wrap "
            "instead of 0.125 in bleed. Not a guarantee of "
            "acceptance."
        ),
        bleed_in=0.125,
        require_bleed_box=False,
        min_image_dpi=300.0,
        provider="ingramspark-cover",
        source_url=("https://help.ingramspark.com/hc/en-us/articles/"
                    "35306346735245-Cover-File-Creation"),
        source_checked="2027-01-01",
        color_check=True,
        min_font_pt=None,
        min_line_pt=None,
    ),
    "cover": Profile(
        name="cover",
        description=(
            "Book cover wrap. No fixed trim is enforced because cover "
            "width depends on page count and spine width; set the exact "
            "size with --trim or a custom profile. Requires a BleedBox "
            "with 0.125 in bleed. Generic preset, not a provider guarantee."
        ),
        trim_width_in=None,
        trim_height_in=None,
        bleed_in=0.125,
        require_bleed_box=True,
        min_image_dpi=300.0,
    ),
}

_PROFILE_FIELDS = {f.name for f in fields(Profile)}
_NUMERIC_FIELDS = {
    "trim_width_in",
    "trim_height_in",
    "tolerance_in",
    "bleed_in",
    "min_image_dpi",
    "max_file_size_mb",
    "safe_margin_in",
    "gutter_margin_in",
    "min_font_pt",
    "min_line_pt",
}
_BOOL_FIELDS = {
    "require_even_pages",
    "spine_text",
    "content_geometry",
    "crop_mark_check",
    "blank_page_check",
    "white_border_check",
    "single_sided",
    "color_check",
    "rtl",
    "require_bleed_box",
    "require_embedded_fonts",
    "allow_mixed_page_sizes",
}


def profile_from_dict(data: Any, source: str = "profile") -> Profile:
    if not isinstance(data, dict):
        raise ProfileError(f"{source}: profile must be a JSON object")
    unknown = sorted(set(data) - _PROFILE_FIELDS)
    if unknown:
        raise ProfileError(
            f"{source}: unknown profile key(s): {', '.join(unknown)}"
        )
    cleaned: dict[str, Any] = {}
    for key, value in data.items():
        if key in _NUMERIC_FIELDS:
            if value is not None and not isinstance(value, (int, float)):
                raise ProfileError(f"{source}: {key} must be a number or null")
            if isinstance(value, bool):
                raise ProfileError(f"{source}: {key} must be a number or null")
            cleaned[key] = None if value is None else float(value)
        elif key in _BOOL_FIELDS:
            if not isinstance(value, bool):
                raise ProfileError(f"{source}: {key} must be true or false")
            cleaned[key] = value
        elif key == "single_sided_start_page":
            if not isinstance(value, int) or isinstance(value, bool):
                raise ProfileError(
                    f"{source}: {key} must be a positive integer")
            cleaned[key] = value
        elif key in ("max_pages", "min_pages", "provider_max_pages",
                     "page_count"):
            if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
                raise ProfileError(f"{source}: {key} must be an integer or null")
            cleaned[key] = value
        else:  # name, description
            if not isinstance(value, str):
                raise ProfileError(f"{source}: {key} must be a string")
            cleaned[key] = value
    return Profile(**cleaned).validate()


def load_profile(name_or_path: str) -> Profile:
    """Load a built-in profile by name, or a custom profile from JSON."""
    if name_or_path in BUILTIN_PROFILES:
        # Return a copy so callers may apply CLI overrides safely.
        return Profile(**BUILTIN_PROFILES[name_or_path].to_dict())
    path = Path(name_or_path)
    if path.suffix.lower() == ".json" or path.is_file():
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ProfileError(
                f"cannot read profile file: {path.name} ({exc.strerror or exc})"
            ) from exc
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ProfileError(
                f"invalid JSON in profile file {path.name}: {exc.msg} "
                f"(line {exc.lineno})"
            ) from exc
        profile = profile_from_dict(data, source=path.name)
        if profile.name == "generic":
            profile.name = path.stem
        return profile
    known = ", ".join(sorted(BUILTIN_PROFILES))
    raise ProfileError(
        f"unknown profile '{name_or_path}' (built-ins: {known}; "
        "or pass a path to a JSON profile file)"
    )
