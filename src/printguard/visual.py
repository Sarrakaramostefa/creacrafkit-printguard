"""Optional, local raster preflight. No files are uploaded or modified.

The CLI invokes a separate worker with a wall-clock timeout. Pixel and page
budgets limit ordinary render allocations, not the PDFium parser itself.
Process separation is NOT a security sandbox. Use OS-level isolation for
untrusted documents. No forms or scripting features are initialized.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path

from . import __version__

MAX_FILE_BYTES = 200 * 1024 * 1024
MAX_PAGE_PIXELS = 16_000_000
BLANK_THRESHOLD = 0.001
COLOR_THRESHOLD = 0.001
DEFAULT_TOTAL_PIXELS = 250_000_000


def _supported_pillow_version(version_string):
    # Match the tested dependency range and reject prereleases/dev builds.
    return bool(re.fullmatch(r"13\.[0-9]+\.[0-9]+(?:\.post[0-9]+)?", version_string))


def _supported_pdfium_version(version_string):
    match = re.fullmatch(r"5\.([0-9]+)\.([0-9]+)(?:\.post[0-9]+)?", version_string)
    return bool(match and tuple(map(int, match.groups())) >= (16, 1))


def validate_config(config):
    for key, low, high in (
        ("dpi", 36, 300), ("max_pages", 1, 2000),
        ("max_total_pixels", 1, 1_000_000_000),
    ):
        value = config[key]
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{key} must be an integer in {low}-{high}")
    if config["mode"] not in ("general", "coloring"):
        raise ValueError("unknown visual mode")
    line_art = config.get("line_art", False)
    if type(line_art) is not bool or (line_art and (config["mode"] != "coloring" or config["dpi"] < 72)):
        raise ValueError("line art requires coloring mode and at least 72 DPI")
    start = config.get("single_sided_start")
    if start is not None and (config["mode"] != "coloring"
                              or type(start) is not int
                              or not 1 <= start <= 2000):
        raise ValueError("single-sided start requires coloring mode and page 1-2000")


def _base_result(path, config):
    return {"tool": "printguard-visual", "version": __version__,
            "file": Path(path).name, "mode": config["mode"],
            "dpi": config["dpi"], "status": "incomplete",
            "total_pages": None, "pages": [], "findings": [],
            "pixels_rendered": 0,
            "notes": ["Raster measurements are heuristic; not a press proof.",
                      "White background; form fields are not initialized.",
                      "No files modified or uploaded. Process is not a sandbox."]}


def _finding(result, code, severity, message, page=None, **details):
    item = {"code": code, "severity": severity, "message": message}
    if page is not None:
        item["page"] = page
    item.update(details)
    result["findings"].append(item)


def _fail(result, code, message, page=None):
    _finding(result, code, "error", message, page)
    return result


METRIC_STRIP_PIXELS = 262_144

def _metrics(image):
    """Measure RGB raster marks in row-major strips, preserving exact hashes.

    The strip budget bounds ordinary intermediate allocations, not the
    original renderer bitmap, a very wide single row, or parser memory.
    """
    from PIL import ImageChops

    width, height = image.size
    count = width * height
    if count < 1:
        raise ValueError("empty raster")
    if image.mode != "RGB":
        raise ValueError("RGB raster required")
    dark = nonwhite = color = 0
    digest = hashlib.sha256(f"{width}x{height}:RGB:".encode("ascii"))
    rows = max(1, METRIC_STRIP_PIXELS // width)
    for top in range(0, height, rows):
        with image.crop((0, top, width, min(top + rows, height))) as tile:
            digest.update(tile.tobytes())
            with tile.convert("L") as gray:
                dark += sum(gray.histogram()[:128])
            r, g, b = tile.split()
            with r, g, b, ImageChops.darker(r, g) as low, ImageChops.lighter(r, g) as high:
                with ImageChops.darker(low, b) as minimum, ImageChops.lighter(high, b) as maximum:
                    nonwhite += sum(minimum.histogram()[:245])
                    with ImageChops.difference(maximum, minimum) as spread:
                        color += sum(spread.histogram()[13:])
    return {"width_px": width, "height_px": height,
            "nonwhite_fraction": round(nonwhite / count, 6),
            "dark_fraction": round(dark / count, 6),
            "color_fraction": round(color / count, 6),
            "blank_candidate": nonwhite / count <= BLANK_THRESHOLD,
            "raster_sha256": digest.hexdigest()}


def scan_visual(path, config):
    """Worker implementation. Raises no promise of complete PDF analysis."""
    path = Path(path)
    validate_config(config)
    result = _base_result(path, config)
    try:
        if not path.is_file():
            return _fail(result, "visual_input_missing", "Input is not a file.")
        if path.stat().st_size > MAX_FILE_BYTES:
            return _fail(result, "visual_file_limit", "Input exceeds 200 MiB.")
    except OSError:
        return _fail(result, "visual_input_unreadable", "Cannot read input.")
    try:
        from importlib.metadata import version
        pillow_version = version("Pillow")
        if not _supported_pillow_version(pillow_version):
            return _fail(result, "visual_pillow_version_unsupported",
                         "Use a tested, patched Pillow 13.x release (install the visual/coloring extra).")
        pdfium_version = version("pypdfium2")
        if not _supported_pdfium_version(pdfium_version):
            return _fail(result, "visual_pdfium_version_unsupported",
                         "Use pypdfium2 >=5.16.1,<6 (install the visual/coloring extra).")
        import pypdfium2 as pdfium
        from PIL import Image  # ensure the optional adapter is available
        result["renderer"] = {"pypdfium2": pdfium_version,
                              "Pillow": pillow_version}
    except ImportError:
        return _fail(result, "visual_dependencies_missing",
                     "Install the optional extra: pip install creacrafkit-printguard[visual]")
    if config.get("line_art"):
        try:
            from scipy import ndimage
            from .line_art import analyze, thumbnail_mask, overlap
            result["renderer"].update({"numpy": version("numpy"), "scipy": version("scipy")})
        except ImportError:
            return _fail(result, "line_art_dependencies_missing",
                         "Install the optional coloring extra.")
    try:
        doc = pdfium.PdfDocument(path)
    except Exception:
        return _fail(result, "visual_open_failed",
                     "Renderer could not open the PDF (encrypted, damaged or unsupported).")
    try:
        count = len(doc)
        result["total_pages"] = count
        if count < 1:
            return _fail(result, "visual_empty_document", "No pages to inspect.")
        start = config.get("single_sided_start")
        if start is not None and start > count:
            return _fail(result, "visual_invalid_start",
                         "Single-sided start is beyond the document.")
        seen = {}
        thumbnails = []
        scale = config["dpi"] / 72
        for index in range(min(count, config["max_pages"])):
            page_no = index + 1
            page = bitmap = image = None
            try:
                page = doc[index]
                width, height = page.get_size()
                if not all(math.isfinite(v) and v > 0 for v in (width, height)):
                    return _fail(result, "visual_invalid_geometry",
                                 "Invalid page geometry.", page_no)
                projected = math.ceil(width * scale) * math.ceil(height * scale)
                if projected > MAX_PAGE_PIXELS:
                    return _fail(result, "visual_page_pixel_limit",
                                 "Page exceeds the 16 million pixel budget; reduce DPI.", page_no)
                if result["pixels_rendered"] + projected > config["max_total_pixels"]:
                    return _fail(result, "visual_total_pixel_limit",
                                 "Total pixel budget reached; scan incomplete.", page_no)
                bitmap = page.render(scale=scale, may_draw_forms=False,
                                     fill_color=(255, 255, 255, 255))
                actual = bitmap.width * bitmap.height
                if (actual > MAX_PAGE_PIXELS or
                        result["pixels_rendered"] + actual > config["max_total_pixels"]):
                    return _fail(result, "visual_raster_pixel_limit",
                                 "Actual raster exceeds pixel budget.", page_no)
                source = bitmap.to_pil()
                try:
                    image = source.convert("RGB")
                finally:
                    source.close()
                metrics = _metrics(image)
                metrics["page"] = page_no
                result["pixels_rendered"] += actual
                result["pages"].append(metrics)
                blank = metrics["blank_candidate"]
                if blank:
                    _finding(result, "visual_blank_candidate", "info",
                             "Raster is almost white; verify intended blank page.", page_no)
                else:
                    digest = metrics["raster_sha256"]
                    if digest in seen:
                        _finding(result, "visual_duplicate_raster", "warning",
                                 "Identical nonblank raster at this resolution.",
                                 page_no, first_page=seen[digest])
                    else:
                        seen[digest] = page_no
                    if config["mode"] == "coloring":
                        if metrics["color_fraction"] > COLOR_THRESHOLD:
                            _finding(result, "visual_colored_pixels", "warning",
                                     "Colored marks detected in coloring mode.", page_no)
                        if metrics["dark_fraction"] <= BLANK_THRESHOLD:
                            _finding(result, "visual_faint_marks", "warning",
                                     "Few dark pixels; review faint artwork.", page_no)
                if (config.get("line_art") and not blank and
                        (start is None or (page_no >= start and (page_no-start)%2 == 0))):
                    art = analyze(image, config["dpi"])
                    metrics["line_art"] = art
                    for key, code, message in (
                        ("tiny_regions", "line_art_tiny_regions", "Small enclosed coloring regions."),
                        ("gap_sensitive_region_increase", "line_art_gap_candidates",
                         "One-pixel closing increased enclosed-region count; review possible gaps.")):
                        if art[key]:
                            _finding(result, code, "warning", message, page_no, count=art[key])
                    thickness = art["local_thickness"]
                    if thickness and thickness["samples"] >= 10 and thickness["thin_fraction"] >= .1:
                        _finding(result, "line_art_thin_ink_candidates", "warning",
                                 "Review thin local ink-ridge measurements.", page_no)
                    mask = thumbnail_mask(image)
                    best, prior = 0.0, None
                    for old_page, old_digest, old_mask in thumbnails:
                        if old_digest == digest:
                            continue
                        score = overlap(mask, old_mask)
                        if score is not None and score > best:
                            best, prior = score, old_page
                    if prior is not None and best >= .90:
                        _finding(result, "line_art_similar_page_candidate", "warning",
                                 "High aligned thumbnail overlap; review possible repeated art.",
                                 page_no, first_page=prior, overlap=round(best, 4))
                    if len(thumbnails) >= 250:
                        thumbnails.pop(0)
                    thumbnails.append((page_no, digest, mask))
                if start is not None and page_no >= start:
                    art_side = (page_no - start) % 2 == 0
                    if art_side and blank:
                        _finding(result, "visual_missing_art_candidate", "warning",
                                 "Expected art side appears almost white.", page_no)
                    if not art_side and not blank:
                        _finding(result, "visual_unexpected_reverse_marks", "warning",
                                 "Expected blank reverse side contains visible marks.", page_no)
            except Exception:
                return _fail(result, "visual_render_failed",
                             "Page render or measurement failed; scan incomplete.", page_no)
            finally:
                # Release PIL before the bitmap whose native buffer it may use.
                for obj in (image, bitmap, page):
                    if obj is not None:
                        obj.close()
        if count > config["max_pages"]:
            return _fail(result, "visual_page_limit",
                         "Configured page limit reached; scan incomplete.")
        result["status"] = "complete"
        return result
    finally:
        doc.close()


def run_visual(path, config, timeout):
    """Run a fresh process so a hung renderer does not hang the CLI."""
    validate_config(config)
    if type(timeout) is not int or not 1 <= timeout <= 600:
        raise ValueError("timeout must be an integer in 1-600 seconds")
    result = _base_result(path, config)
    try:
        worker = subprocess.run(
            [sys.executable, "-m", "printguard.visual", str(path),
             json.dumps(config, allow_nan=False)],
            capture_output=True, encoding="utf-8", errors="replace",
            timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return _fail(result, "visual_timeout", "Worker exceeded time limit; scan incomplete.")
    except OSError:
        return _fail(result, "visual_worker_failed", "Could not start renderer worker.")
    if worker.returncode != 0:
        return _fail(result, "visual_worker_failed", "Renderer worker exited unexpectedly.")
    try:
        payload = json.loads(worker.stdout)
        if (not isinstance(payload, dict)
                or payload.get("status") not in ("complete", "incomplete")
                or not isinstance(payload.get("findings"), list)
                or not isinstance(payload.get("pages"), list)):
            raise ValueError("invalid result")
        return payload
    except (ValueError, TypeError):
        return _fail(result, "visual_worker_failed", "Renderer returned an invalid result.")


def add_visual_parser(sub):
    parser = sub.add_parser("visual", help="Optional local raster preflight (install [visual]).")
    parser.add_argument("path")
    parser.add_argument("--mode", choices=("general", "coloring"), default="general")
    parser.add_argument("--dpi", type=int, default=144)
    parser.add_argument("--max-pages", type=int, default=250)
    parser.add_argument("--max-total-pixels", type=int, default=DEFAULT_TOTAL_PIXELS)
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--single-sided-start", type=int)
    parser.add_argument("--line-art", action="store_true", help="Experimental geometry; install [coloring].")
    parser.add_argument("--strict-warnings", action="store_true")
    parser.add_argument("--format", choices=("json", "text"), default="text")


def visual_cli(args):
    config = {key: getattr(args, key) for key in
              ("mode", "dpi", "max_pages", "max_total_pixels", "single_sided_start", "line_art")}
    try:
        result = run_visual(args.path, config, args.timeout)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))
    else:
        # Do not echo potentially hostile path names or arbitrary PDF strings.
        print(f"Visual scan: {result['status']}; {len(result['pages'])}/"
              f"{result['total_pages']} pages at {result['dpi']} DPI")
        for item in result["findings"]:
            page = f" page {item['page']}" if "page" in item else ""
            print(f"[{item['severity']}] {item['code']}{page}: {item['message']}")
        print("Heuristic raster checks; not a press proof or security certification.")
    if result["status"] != "complete":
        return 2
    if args.strict_warnings and any(x["severity"] == "warning"
                                    for x in result["findings"]):
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(2)
    config = json.loads(sys.argv[2])
    print(json.dumps(scan_visual(sys.argv[1], config),
                     ensure_ascii=True, allow_nan=False))
