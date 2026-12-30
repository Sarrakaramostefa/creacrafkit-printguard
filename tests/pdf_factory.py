"""Programmatic generation of original test PDFs (no binary fixtures).

Every PDF used by the test-suite and the examples is generated from scratch
with pypdf at run time, so the repository contains no committed binaries.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from pypdf import PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

INCH = 72.0


def _font_dict(writer: PdfWriter, kind: str) -> DictionaryObject:
    font = DictionaryObject()
    font.update({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
    })
    if kind == "standard":
        font[NameObject("/BaseFont")] = NameObject("/Helvetica")
    elif kind == "embedded":
        font[NameObject("/BaseFont")] = NameObject("/ABCDEF+SyntheticSans")
        font_file = DecodedStreamObject()
        # Synthetic placeholder bytes: PrintGuard only checks that an
        # embedded font file stream exists; it never parses the font.
        font_file.set_data(b"synthetic-font-program-placeholder")
        descriptor = DictionaryObject()
        descriptor.update({
            NameObject("/Type"): NameObject("/FontDescriptor"),
            NameObject("/FontName"): NameObject("/ABCDEF+SyntheticSans"),
            NameObject("/Flags"): NumberObject(4),
            NameObject("/FontFile2"): writer._add_object(font_file),
        })
        font[NameObject("/FontDescriptor")] = writer._add_object(descriptor)
    elif kind == "not-embedded":
        font[NameObject("/BaseFont")] = NameObject("/SyntheticSans")
        descriptor = DictionaryObject()
        descriptor.update({
            NameObject("/Type"): NameObject("/FontDescriptor"),
            NameObject("/FontName"): NameObject("/SyntheticSans"),
            NameObject("/Flags"): NumberObject(4),
        })
        font[NameObject("/FontDescriptor")] = writer._add_object(descriptor)
    elif kind == "unknown":
        # No FontDescriptor at all: embedding cannot be confirmed.
        font[NameObject("/BaseFont")] = NameObject("/MysteryFont")
    else:  # pragma: no cover
        raise ValueError(kind)
    return font


def make_pdf(
    path: Path,
    pages: Optional[list[dict]] = None,
    password: Optional[str] = None,
) -> Path:
    """Create a PDF. Each page dict may contain:

    width_in, height_in   media box size (default 8.5 x 11)
    trim_inset_in         inset TrimBox by this amount on every side
    bleed_box             True to set BleedBox = MediaBox
    font                  None | "standard" | "embedded" | "not-embedded"
                          | "unknown"
    image_px              (width_px, height_px) synthetic RGB image
    image_display_in      (width_in, height_in) placement size
    place_image           False to include the image without placing it
    """
    writer = PdfWriter()
    for spec in pages or [{}]:
        width = spec.get("width_in", 8.5) * INCH
        height = spec.get("height_in", 11.0) * INCH
        page = writer.add_blank_page(width, height)

        inset = spec.get("trim_inset_in")
        if inset is not None:
            i = inset * INCH
            page.trimbox.lower_left = (i, i)
            page.trimbox.upper_right = (width - i, height - i)
        if spec.get("bleed_box"):
            page.bleedbox.lower_left = (0, 0)
            page.bleedbox.upper_right = (width, height)

        resources = DictionaryObject()
        content = b""
        if spec.get("font"):
            fonts = DictionaryObject()
            fonts[NameObject("/F1")] = writer._add_object(
                _font_dict(writer, spec["font"]))
            resources[NameObject("/Font")] = fonts
            content += b"BT /F1 24 Tf 72 720 Td (PrintGuard) Tj ET\n"
        if spec.get("image_px"):
            px_w, px_h = spec["image_px"]
            image = DecodedStreamObject()
            image.set_data(bytes([128, 64, 32]) * (px_w * px_h))
            image.update({
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Image"),
                NameObject("/Width"): NumberObject(px_w),
                NameObject("/Height"): NumberObject(px_h),
                NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
                NameObject("/BitsPerComponent"): NumberObject(8),
            })
            xobjects = DictionaryObject()
            xobjects[NameObject("/Im1")] = writer._add_object(image)
            resources[NameObject("/XObject")] = xobjects
            if spec.get("place_image", True):
                disp_w, disp_h = spec.get("image_display_in", (1.0, 1.0))
                content += (
                    f"q {disp_w * INCH:g} 0 0 {disp_h * INCH:g} 72 72 cm "
                    "/Im1 Do Q\n"
                ).encode("ascii")
        if resources:
            page[NameObject("/Resources")] = resources
        if content:
            stream = DecodedStreamObject()
            stream.set_data(content)
            page[NameObject("/Contents")] = writer._add_object(stream)

    if password:
        writer.encrypt(user_password=password)
    with Path(path).open("wb") as handle:
        writer.write(handle)
    return Path(path)
