#!/usr/bin/env python3
"""Generate an original sample PDF for trying PrintGuard.

Creates a 3-page coloring-book-sized PDF (8.5 x 11 in trim, 0.125 in bleed,
one synthetic 600x600 px image placed at 2 x 2 in = 300 DPI per page).
No third-party artwork or fonts are used.

Usage:
    python examples/make_sample_pdf.py [output.pdf]
    printguard check --profile coloring-book sample.pdf
"""

from __future__ import annotations

import sys
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

INCH = 72.0
BLEED = 0.125 * INCH


def make_sample(path: Path) -> Path:
    writer = PdfWriter()
    for _ in range(3):
        width = (8.5 + 0.25) * INCH   # trim + bleed on both sides
        height = (11.0 + 0.25) * INCH
        page = writer.add_blank_page(width, height)
        page.trimbox.lower_left = (BLEED, BLEED)
        page.trimbox.upper_right = (width - BLEED, height - BLEED)
        page.bleedbox.lower_left = (0, 0)
        page.bleedbox.upper_right = (width, height)

        image = DecodedStreamObject()
        image.set_data(bytes([200, 200, 200]) * (600 * 600))
        image.update({
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(600),
            NameObject("/Height"): NumberObject(600),
            NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
            NameObject("/BitsPerComponent"): NumberObject(8),
        })
        # Keep the sample small: flate_encode returns a new encoded
        # stream object (it does not mutate in place).
        image = image.flate_encode()
        xobjects = DictionaryObject()
        xobjects[NameObject("/Im1")] = writer._add_object(image)
        resources = DictionaryObject()
        resources[NameObject("/XObject")] = xobjects
        page[NameObject("/Resources")] = resources

        content = DecodedStreamObject()
        # Place the 600x600 px image at 2 x 2 in -> 300 effective DPI.
        content.set_data(b"q 144 0 0 144 100 100 cm /Im1 Do Q\n")
        page[NameObject("/Contents")] = writer._add_object(content)

    with path.open("wb") as handle:
        writer.write(handle)
    return path


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("sample.pdf")
    print(f"Wrote {make_sample(target)}")
