"""Experimental raster geometry; not a verdict on artistic quality."""
import math

MAX_PIXELS = 4_000_000
MAX_COMPONENTS = 250_000


def analyze(image, dpi):
    """Measure enclosed white regions, gap sensitivity, density and ink width.

    Coordinates refer to the analysis raster. A one-pixel closing probe
    may create or remove regions; it is not proof of an accidental gap.
    """
    import numpy as np
    from PIL import Image
    from scipy import ndimage as ndi

    if not math.isfinite(dpi) or dpi < 72:
        raise ValueError("line art requires at least 72 DPI")
    ow, oh = image.size
    scale = min(1.0, math.sqrt(MAX_PIXELS / (ow * oh)))
    w, h = max(1, int(ow * scale)), max(1, int(oh * scale))
    if min(w, h) < 3:
        raise ValueError("analysis raster too narrow")
    with image.convert("L") as gray:
        if (w, h) != gray.size:
            with gray.resize((w, h), Image.Resampling.LANCZOS) as resized:
                ink = np.asarray(resized) < 128
        else:
            ink = np.asarray(gray) < 128
    dx, dy = 25.4 * ow / (dpi * w), 25.4 * oh / (dpi * h)
    cross = ndi.generate_binary_structure(2, 1)

    def regions(mask, details=False):
        labels, count = ndi.label(~mask, structure=cross)
        if count > MAX_COMPONENTS:
            raise ValueError("component budget exceeded")
        sizes = np.bincount(labels.ravel(), minlength=count + 1)
        interior = np.ones(count + 1, dtype=bool)
        exterior = np.unique(np.concatenate(
            [labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
        interior[0] = False
        interior[exterior] = False
        ids = np.flatnonzero(interior)
        tiny = ids[sizes[ids] * dx * dy < 4.0]
        result = {"enclosed_regions": int(ids.size), "tiny_regions": int(tiny.size)}
        if details:
            selected = tiny[np.argsort(sizes[tiny], kind="stable")[:30]]
            boxes = ndi.find_objects(labels, max_label=count) if len(selected) else []
            result["small_regions"] = [
                {"area_mm2": round(float(sizes[i] * dx * dy), 4),
                 "bbox_px": [int(boxes[i-1][1].start), int(boxes[i-1][0].start),
                             int(boxes[i-1][1].stop), int(boxes[i-1][0].stop)]}
                for i in selected]
        return result

    result = regions(ink, True)
    padded = np.pad(ink, 1, constant_values=False)
    closed = ndi.binary_closing(padded, structure=cross)[1:-1, 1:-1]
    probe = regions(closed)
    result["closing_probe_regions"] = probe["enclosed_regions"]
    result["gap_sensitive_region_increase"] = max(
        0, probe["enclosed_regions"] - result["enclosed_regions"])
    result["analysis_size_px"] = [w, h]
    result["analysis_dpi_xy"] = [round(25.4/dx, 3), round(25.4/dy, 3)]
    result["downsampled"] = (w, h) != (ow, oh)
    result["ink_fraction"] = round(float(ink.mean()), 6)
    result["density_grid"] = [[round(float(cell.mean()), 6)
                               for cell in np.array_split(row, 3, axis=1)]
                              for row in np.array_split(ink, 3, axis=0)]
    result["local_thickness"] = None
    if ink.any():
        distance = ndi.distance_transform_edt(padded, sampling=(dy, dx))[1:-1, 1:-1]
        ridges = ink & (distance >= ndi.maximum_filter(distance, size=3))
        widths = np.maximum(0, 2 * distance[ridges] - min(dx, dy))
        if widths.size:
            result["local_thickness"] = {
                "median_mm": round(float(np.median(widths)), 4),
                "p10_mm": round(float(np.percentile(widths, 10)), 4),
                "thin_fraction": round(float((widths < 0.15).mean()), 6),
                "samples": int(widths.size)}
    return result


def thumbnail_mask(image):
    """Aligned 128x128 ink thumbnail; not semantic similarity."""
    import numpy as np
    from PIL import Image
    with image.convert("L") as thumb, Image.new("L", (128, 128), 255) as canvas:
        thumb.thumbnail(canvas.size, Image.Resampling.LANCZOS)
        canvas.paste(thumb, ((128-thumb.width)//2, (128-thumb.height)//2))
        return np.asarray(canvas) < 220


def overlap(a, b):
    import numpy as np
    union = np.count_nonzero(a | b)
    return float(np.count_nonzero(a & b) / union) if union >= 20 else None
