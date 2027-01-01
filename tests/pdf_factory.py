"""Programmatic generation of original test PDFs (no binary fixtures).

Every PDF used by the test-suite and the examples is generated from scratch
with pypdf at run time, so the repository contains no committed binaries.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    TextStringObject as _text_string,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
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
    elif kind == "widths":
        # Helvetica with declared widths (500/1000 em for every glyph)
        # and ascent/descent, for exact text-geometry assertions.
        font[NameObject("/BaseFont")] = NameObject("/Helvetica")
        font[NameObject("/FirstChar")] = NumberObject(32)
        font[NameObject("/LastChar")] = NumberObject(126)
        font[NameObject("/Widths")] = ArrayObject(
            [NumberObject(500)] * 95)
        descriptor = DictionaryObject()
        descriptor.update({
            NameObject("/Type"): NameObject("/FontDescriptor"),
            NameObject("/FontName"): NameObject("/Helvetica"),
            NameObject("/Flags"): NumberObject(4),
            NameObject("/Ascent"): NumberObject(800),
            NameObject("/Descent"): NumberObject(-200),
            NameObject("/MissingWidth"): NumberObject(500),
        })
        font[NameObject("/FontDescriptor")] = writer._add_object(descriptor)
    elif kind == "unknown":
        # No FontDescriptor at all: embedding cannot be confirmed.
        font[NameObject("/BaseFont")] = NameObject("/MysteryFont")
    else:  # pragma: no cover
        raise ValueError(kind)
    return font


def _unicode_font_dict(writer: PdfWriter, kind: str,
                       text: str) -> tuple:
    """Font dict with ToUnicode CMap; returns (font, hex Tj string)."""
    chars = sorted(set(text))
    if len(chars) > 255:  # pragma: no cover - test helper guard
        raise ValueError("unicode_text supports at most 255 distinct chars")
    codes = {char: index + 1 for index, char in enumerate(chars)}
    cmap = (
        "/CIDInit /ProcSet findresource begin\n12 dict begin\n"
        "begincmap\n/CIDSystemInfo << /Registry (Adobe) "
        "/Ordering (UCS) /Supplement 0 >> def\n"
        "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        f"{len(chars)} beginbfchar\n"
        + "".join(f"<{codes[c]:02X}> <{ord(c):04X}>\n" for c in chars)
        + "endbfchar\nendcmap\n"
        "CMapName currentdict /CMap defineresource pop\nend\nend\n")
    to_unicode = DecodedStreamObject()
    to_unicode.set_data(cmap.encode("ascii"))
    font = _font_dict(writer, kind)
    font[NameObject("/Encoding")] = NameObject("/WinAnsiEncoding")
    font[NameObject("/ToUnicode")] = writer._add_object(to_unicode)
    return font, "".join(f"{codes[c]:02X}" for c in text)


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
    image_at_in           (x, y) placement origin in inches (default 1, 1)
    text_at_in            (x, y) baseline origin for the font text sample
    text                  sample text (default "PrintGuard")
    font_size             sample text size in points (default 24)
    rect_in               (x, y, w, h) painted rectangle in inches
    rect_paint            "f" (default) or "S" for the rectangle
    raw_content           extra content-stream bytes/str appended as-is
    rotation              /Rotate value in degrees
    user_unit             /UserUnit value
    form_content          bytes/str painted via a Form XObject
    form_matrix           6-tuple Form XObject /Matrix
    image_color_space     image /ColorSpace name (default /DeviceRGB)
    extgstate             {"/GS1": {"/ca": 0.5, "/OP": True}} resources
    color_spaces          {"/CS1": ["/Separation", "/Spot", ...]}
                          named ColorSpace resources (names/numbers)
    output_intent         True to add a catalog /OutputIntents entry
    unicode_text          arbitrary Unicode text (e.g. Arabic) drawn
                          via a simple font with a ToUnicode CMap
                          mapping one-byte codes to the characters;
                          extraction then returns the exact code
                          points (order may be reversed for RTL)
    unicode_font          font kind for unicode_text (default
                          "embedded"; same kinds as font)
    catalog_lang          catalog /Lang value, e.g. "ar-EG"
    viewer_direction      catalog /ViewerPreferences /Direction,
                          e.g. "R2L"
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

        if spec.get("rotation"):
            page[NameObject("/Rotate")] = NumberObject(spec["rotation"])
        if spec.get("user_unit"):
            page[NameObject("/UserUnit")] = FloatObject(spec["user_unit"])
        resources = DictionaryObject()
        content = b""
        if spec.get("font"):
            fonts = DictionaryObject()
            fonts[NameObject("/F1")] = writer._add_object(
                _font_dict(writer, spec["font"]))
            resources[NameObject("/Font")] = fonts
            tx, ty = spec.get("text_at_in", (1.0, 10.0))
            size = spec.get("font_size", 24)
            text = spec.get("text", "PrintGuard")
            content += (
                f"BT /F1 {size:g} Tf {tx * INCH:g} {ty * INCH:g} Td "
                f"({text}) Tj ET\n"
            ).encode("ascii")
        if spec.get("unicode_text"):
            font, hex_text = _unicode_font_dict(
                writer, spec.get("unicode_font", "embedded"),
                spec["unicode_text"])
            fonts = resources.get("/Font") or DictionaryObject()
            fonts[NameObject("/F2")] = writer._add_object(font)
            resources[NameObject("/Font")] = fonts
            tx, ty = spec.get("text_at_in", (1.0, 10.0))
            size = spec.get("font_size", 24)
            content += (
                f"BT /F2 {size:g} Tf {tx * INCH:g} {ty * INCH:g} Td "
                f"<{hex_text}> Tj ET\n"
            ).encode("ascii")
        if spec.get("image_px"):
            px_w, px_h = spec["image_px"]
            image = DecodedStreamObject()
            components = {"/DeviceGray": 1, "/DeviceRGB": 3,
                          "/DeviceCMYK": 4}.get(
                              spec.get("image_color_space",
                                       "/DeviceRGB"), 3)
            image.set_data(bytes([128] * components) * (px_w * px_h))
            image.update({
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Image"),
                NameObject("/Width"): NumberObject(px_w),
                NameObject("/Height"): NumberObject(px_h),
                NameObject("/ColorSpace"): NameObject(
                    spec.get("image_color_space", "/DeviceRGB")),
                NameObject("/BitsPerComponent"): NumberObject(8),
            })
            xobjects = DictionaryObject()
            xobjects[NameObject("/Im1")] = writer._add_object(image)
            resources[NameObject("/XObject")] = xobjects
            if spec.get("place_image", True):
                disp_w, disp_h = spec.get("image_display_in", (1.0, 1.0))
                ix, iy = spec.get("image_at_in", (1.0, 1.0))
                content += (
                    f"q {disp_w * INCH:g} 0 0 {disp_h * INCH:g} "
                    f"{ix * INCH:g} {iy * INCH:g} cm /Im1 Do Q\n"
                ).encode("ascii")
        if spec.get("rect_in"):
            rx, ry, rw, rh = spec["rect_in"]
            paint = spec.get("rect_paint", "f")
            content += (
                f"{rx * INCH:g} {ry * INCH:g} {rw * INCH:g} "
                f"{rh * INCH:g} re {paint}\n"
            ).encode("ascii")
        if spec.get("form_content") is not None:
            form = DecodedStreamObject()
            form_data = spec["form_content"]
            form.set_data(form_data.encode("ascii")
                          if isinstance(form_data, str) else form_data)
            form.update({
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Form"),
                NameObject("/BBox"): ArrayObject(
                    [NumberObject(0), NumberObject(0),
                     NumberObject(int(width)), NumberObject(int(height))]),
            })
            if spec.get("form_matrix"):
                form[NameObject("/Matrix")] = ArrayObject(
                    [FloatObject(v) for v in spec["form_matrix"]])
            xobjects = resources.get("/XObject") or DictionaryObject()
            xobjects[NameObject("/Fm1")] = writer._add_object(form)
            resources[NameObject("/XObject")] = xobjects
            content += b"/Fm1 Do\n"
        if spec.get("extgstate"):
            states = DictionaryObject()
            for name, entries in spec["extgstate"].items():
                state = DictionaryObject()
                state[NameObject("/Type")] = NameObject("/ExtGState")
                for key, value in entries.items():
                    if isinstance(value, bool):
                        from pypdf.generic import BooleanObject
                        state[NameObject(key)] = BooleanObject(value)
                    elif isinstance(value, str):
                        state[NameObject(key)] = NameObject(value)
                    else:
                        state[NameObject(key)] = FloatObject(value)
                states[NameObject(name)] = writer._add_object(state)
            resources[NameObject("/ExtGState")] = states
        if spec.get("color_spaces"):
            spaces = DictionaryObject()
            for name, definition in spec["color_spaces"].items():
                if isinstance(definition, str):
                    spaces[NameObject(name)] = NameObject(definition)
                else:
                    spaces[NameObject(name)] = ArrayObject(
                        NameObject(v) if isinstance(v, str)
                        else NumberObject(v) for v in definition)
            resources[NameObject("/ColorSpace")] = spaces
        if spec.get("raw_content"):
            raw = spec["raw_content"]
            content += raw.encode("ascii") if isinstance(raw, str) else raw
        if resources:
            page[NameObject("/Resources")] = resources
        if content:
            stream = DecodedStreamObject()
            stream.set_data(content)
            page[NameObject("/Contents")] = writer._add_object(stream)

    if any(spec.get("output_intent") for spec in pages or [{}]):
        profile_stream = DecodedStreamObject()
        profile_stream.set_data(b"synthetic-icc-profile-placeholder")
        profile_stream.update({NameObject("/N"): NumberObject(4)})
        intent = DictionaryObject()
        intent.update({
            NameObject("/Type"): NameObject("/OutputIntent"),
            NameObject("/S"): NameObject("/GTS_PDFX"),
            NameObject("/OutputConditionIdentifier"):
                _text_string("Synthetic CMYK"),
            NameObject("/DestOutputProfile"):
                writer._add_object(profile_stream),
        })
        writer._root_object[NameObject("/OutputIntents")] = ArrayObject(
            [writer._add_object(intent)])
    for spec in pages or [{}]:
        if spec.get("catalog_lang"):
            writer._root_object[NameObject("/Lang")] = _text_string(
                spec["catalog_lang"])
            break
    for spec in pages or [{}]:
        if spec.get("viewer_direction"):
            prefs = DictionaryObject()
            prefs[NameObject("/Direction")] = NameObject(
                "/" + spec["viewer_direction"].lstrip("/"))
            writer._root_object[NameObject("/ViewerPreferences")] = prefs
            break
    if password:
        writer.encrypt(user_password=password)
    with Path(path).open("wb") as handle:
        writer.write(handle)
    return Path(path)
