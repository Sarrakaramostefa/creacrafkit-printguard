"""Report rendering: human text, JSON, and standalone HTML.

All values interpolated into HTML are escaped with :func:`html.escape`, so a
hostile file name such as ``<script>...pdf`` cannot inject markup.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any

# File names, font names, and profile text come from untrusted input.
# Control characters (including ANSI escape sequences) must not reach a
# terminal verbatim, and lone surrogates (from non-UTF-8 file names or
# JSON \uD800-style escapes) crash UTF-8 output encoding.
_UNSAFE_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]")


def _clean(value: Any) -> Any:
    """Recursively replace unsafe characters in strings with U+FFFD."""
    if isinstance(value, str):
        return _UNSAFE_CHARS.sub("\ufffd", value)
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clean(item) for item in value]
    return value

from . import __version__
from .checker import FileReport
from .profiles import Profile

SCHEMA_VERSION = 1


def build_payload(reports: list[FileReport], profile: Profile) -> dict[str, Any]:
    totals = {"error": 0, "warning": 0, "info": 0}
    for report in reports:
        for key, value in report.counts().items():
            totals[key] += value
    if totals["error"]:
        status = "fail"
    elif totals["warning"]:
        status = "warn"
    else:
        status = "pass"
    return _clean({
        "tool": "creacrafkit-printguard",
        "tool_version": __version__,
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "profile": profile.to_dict(),
        "file_count": len(reports),
        "totals": totals,
        "files": [r.to_dict() for r in reports],
        "notes": [
            "Checks run locally; no file is uploaded anywhere.",
            "Profiles are generic presets and do not guarantee acceptance "
            "by Amazon KDP or any other print provider.",
            "Font embedding and image DPI carry certainty fields; values "
            "that cannot be determined honestly are reported as null.",
            "Content geometry (when enabled) is in pages[]."
            "content_geometry with distances to trim in mm; text width "
            "may be approximate and clipping paths are not modelled.",
            "Arabic/RTL check is in the per-file rtl section: "
            "extractable-text Arabic/presentation-form counts and "
            "pages, catalog /Lang and ViewerPreferences direction, "
            "fonts on Arabic pages. KDP basis verified 2027-01-01: "
            "Arabic is eBook only (no Arabic paperback); RTL "
            "paperback printing only in Hebrew, Yiddish, Japanese. "
            "Extraction order is not reading order.",
            "Color check (when enabled) is in the per-file color "
            "section: painted color-space families with pages, "
            "transparency/overprint, OutputIntents, small-text and "
            "thin-line aggregates. KDP thresholds are labelled with "
            "source and check date; other thresholds are heuristic.",
        ],
    })


def render_json(reports: list[FileReport], profile: Profile) -> str:
    return json.dumps(build_payload(reports, profile), indent=2,
                      ensure_ascii=False) + "\n"


def render_text(reports: list[FileReport], profile: Profile) -> str:
    payload = build_payload(reports, profile)
    lines = [
        f"CreaCrafKit PrintGuard {__version__} — profile: "
        f"{_clean(profile.name)}",
        f"Overall: {payload['status'].upper()} "
        f"({payload['file_count']} file(s), "
        f"{payload['totals']['error']} error(s), "
        f"{payload['totals']['warning']} warning(s), "
        f"{payload['totals']['info']} info)",
        "",
    ]
    for report in reports:
        lines.append(f"[{report.status.upper()}] {_clean(report.file)}")
        if report.page_count is not None:
            sizes = sorted({
                f"{p['size']['width_in']:g} x {p['size']['height_in']:g} in"
                for p in report.pages
            })
            lines.append(
                f"  pages: {report.page_count}"
                + (f" | page size(s): {', '.join(sizes)}" if sizes else "")
                + f" | fonts: {len(report.fonts)}"
                + f" | images: {len(report.images)}"
                + (" | encrypted" if report.encrypted else "")
            )
        if report.color.get("enabled"):
            families = ", ".join(
                f"{name} x{entry['count']}"
                for name, entry in report.color["families"].items())
            lines.append(
                "  color: " + (families or "no painted color found")
                + f" | small text: {report.color['small_text']['count']}"
                + f" | thin lines: {report.color['thin_lines']['count']}"
                + f" | transparency: "
                  f"{report.color['transparency']['count']}")
        if report.rtl.get("enabled") and (
                report.rtl["rtl"] or report.rtl["arabic_chars"]
                or report.rtl["presentation_form_chars"]):
            lines.append(
                "  rtl: " + ("RTL pagination" if report.rtl["rtl"]
                             else "LTR pagination")
                + f" | Arabic chars: {report.rtl['arabic_chars']}"
                + " | presentation forms: "
                + f"{report.rtl['presentation_form_chars']}"
                + " | Arabic pages: "
                + (", ".join(str(p) for p in
                             report.rtl["arabic_pages"][:20]) or "none"))
        for issue in report.issues:
            where = f" (page {issue.page})" if issue.page else ""
            lines.append(f"  {issue.severity.upper():7s} "
                         f"[{issue.code}]{where} {_clean(issue.message)}")
        if not report.issues:
            lines.append("  no issues found")
        lines.append("")
    lines.append("Note: generic preflight only; this does not guarantee "
                 "acceptance by any print provider.")
    return "\n".join(lines) + "\n"


def _esc(value: Any) -> str:
    return html.escape(_clean("" if value is None else str(value)),
                       quote=True)


def render_html(reports: list[FileReport], profile: Profile) -> str:
    payload = build_payload(reports, profile)
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>CreaCrafKit PrintGuard report</title>",
        "<style>"
        "body{font-family:system-ui,sans-serif;margin:2rem;color:#1a1a1a}"
        "table{border-collapse:collapse;margin:1rem 0}"
        "th,td{border:1px solid #ccc;padding:.35rem .6rem;text-align:left}"
        ".error{color:#b00020;font-weight:600}.warning{color:#9a6a00;"
        "font-weight:600}.info{color:#555}.fail{color:#b00020}"
        ".warn{color:#9a6a00}.pass{color:#137333}code{background:#f2f2f2;"
        "padding:.1rem .3rem;border-radius:3px}</style></head><body>",
        "<h1>CreaCrafKit PrintGuard report</h1>",
        f"<p>Profile: <code>{_esc(profile.name)}</code> &middot; "
        f"Overall: <strong class=\"{_esc(payload['status'])}\">"
        f"{_esc(payload['status'].upper())}</strong> &middot; "
        f"{_esc(payload['file_count'])} file(s), "
        f"{_esc(payload['totals']['error'])} error(s), "
        f"{_esc(payload['totals']['warning'])} warning(s)</p>",
    ]
    for report in reports:
        parts.append(
            f"<h2 class=\"{_esc(report.status)}\">"
            f"{_esc(report.status.upper())} — {_esc(report.file)}</h2>")
        if report.page_count is not None:
            parts.append(
                f"<p>Pages: {_esc(report.page_count)} &middot; "
                f"Fonts: {_esc(len(report.fonts))} &middot; "
                f"Images: {_esc(len(report.images))}"
                + (" &middot; Encrypted" if report.encrypted else "")
                + "</p>")
        if report.color.get("enabled"):
            families = ", ".join(
                f"{name} x{entry['count']}"
                for name, entry in report.color["families"].items())
            parts.append(
                "<p>Color: " + _esc(families or "no painted color found")
                + " &middot; Small text: "
                + _esc(report.color["small_text"]["count"])
                + " &middot; Thin lines: "
                + _esc(report.color["thin_lines"]["count"])
                + " &middot; Transparency: "
                + _esc(report.color["transparency"]["count"]) + "</p>")
        if report.rtl.get("enabled") and (
                report.rtl["rtl"] or report.rtl["arabic_chars"]
                or report.rtl["presentation_form_chars"]):
            parts.append(
                "<p>RTL: " + _esc("RTL pagination" if report.rtl["rtl"]
                                   else "LTR pagination")
                + " &middot; Arabic chars: "
                + _esc(report.rtl["arabic_chars"])
                + " &middot; Presentation forms: "
                + _esc(report.rtl["presentation_form_chars"])
                + " &middot; Arabic pages: "
                + _esc(", ".join(str(p) for p in
                                 report.rtl["arabic_pages"][:20])
                       or "none") + "</p>")
        if report.pages:
            parts.append("<table><tr><th scope='col'>Page</th><th scope='col'>Size (in)</th>"
                         "<th scope='col'>Size (mm)</th><th scope='col'>TrimBox</th>"
                         "<th scope='col'>BleedBox</th></tr>")
            for page in report.pages:
                size = page["size"]
                parts.append(
                    "<tr>"
                    f"<td>{_esc(page['page'])}</td>"
                    f"<td>{_esc(size['width_in'])} x "
                    f"{_esc(size['height_in'])}</td>"
                    f"<td>{_esc(size['width_mm'])} x "
                    f"{_esc(size['height_mm'])}</td>"
                    f"<td>{'yes' if page['boxes']['trim'] else 'no'}</td>"
                    f"<td>{'yes' if page['boxes']['bleed'] else 'no'}</td>"
                    "</tr>")
            parts.append("</table>")
        if report.fonts:
            parts.append("<h3>Fonts</h3><table><tr><th scope='col'>Font</th>"
                         "<th scope='col'>Embedded</th><th scope='col'>Certainty</th></tr>")
            for font in report.fonts:
                embedded = {True: "yes", False: "no", None: "unknown"}[
                    font["embedded"]]
                parts.append(
                    f"<tr><td>{_esc(font['name'])}</td>"
                    f"<td>{_esc(embedded)}</td>"
                    f"<td>{_esc(font['embedding_certainty'])}</td></tr>")
            parts.append("</table>")
        if report.images:
            parts.append("<h3>Images</h3><table><tr><th scope='col'>Page</th>"
                         "<th scope='col'>Pixels</th><th scope='col'>Effective DPI</th></tr>")
            for image in report.images:
                dpi = image["effective_dpi"]
                parts.append(
                    f"<tr><td>{_esc(image['page'])}</td>"
                    f"<td>{_esc(image['width_px'])}x"
                    f"{_esc(image['height_px'])}</td>"
                    f"<td>{_esc(dpi) if dpi is not None else 'unknown'}"
                    "</td></tr>")
            parts.append("</table>")
        if report.issues:
            parts.append("<h3>Issues</h3><table><tr><th scope='col'>Severity</th>"
                         "<th scope='col'>Code</th><th scope='col'>Page</th><th scope='col'>Message</th></tr>")
            for issue in report.issues:
                parts.append(
                    f"<tr><td class=\"{_esc(issue.severity)}\">"
                    f"{_esc(issue.severity)}</td>"
                    f"<td><code>{_esc(issue.code)}</code></td>"
                    f"<td>{_esc(issue.page or '')}</td>"
                    f"<td>{_esc(issue.message)}</td></tr>")
            parts.append("</table>")
        else:
            parts.append("<p>No issues found.</p>")
    parts.append(
        "<hr><p><small>Generated locally by CreaCrafKit PrintGuard "
        f"{_esc(__version__)}. Generic preflight only; this does not "
        "guarantee acceptance by Amazon KDP or any other print provider."
        "</small></p></body></html>")
    return "\n".join(parts) + "\n"
