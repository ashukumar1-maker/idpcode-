"""OCR/MICR-style numeric lines from the PDF text layer (type 'other'; never a Barcode symbology).

Born-digital pages only. A page with no usable text layer reports other_lines = 'not_available' so an empty list
is never ambiguous.
"""
from __future__ import annotations

import ctypes

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from . import textlayer
from .config import Config
from .geometry import Frame, user_to_frame


def _font_name(textpage, index: int) -> str:
    buf = ctypes.create_string_buffer(256)
    flags = ctypes.c_int()
    n = pdfium_c.FPDFText_GetFontInfo(textpage.raw, index, buf, 256, ctypes.byref(flags))
    return buf.value.decode("latin-1", "replace").lower() if n > 0 else ""


def font_names(page: pdfium.PdfPage) -> dict[str, int]:
    """Character count per font name (names are not document content). Used for diagnostics."""
    tp = page.get_textpage()
    counts: dict[str, int] = {}
    for i in range(tp.count_chars()):
        name = _font_name(tp, i)
        counts[name] = counts.get(name, 0) + 1
    return counts


def find_other_lines(page: pdfium.PdfPage, frame: Frame, cfg: Config) -> tuple[str, list[dict]]:
    tp = page.get_textpage()
    n = tp.count_chars()
    if not textlayer.text_layer_usable(n, cfg):
        return "not_available", []
    text = tp.get_text_range(0, n)
    runs: list[list[int]] = []
    cur: list[int] = []
    cur_font = None
    last_box = None
    for i in range(n):
        ch = text[i] if i < len(text) else ""
        if ch in ("\r", "\n"):
            if cur:
                runs.append(cur)
            cur, cur_font, last_box = [], None, None
            continue
        font = _font_name(tp, i)
        box = tp.get_charbox(i)
        jump = last_box is not None and abs(box[1] - last_box[1]) > 0.6 * max(1e-6, box[3] - box[1])
        if cur and (font != cur_font or jump):
            runs.append(cur)
            cur = []
        cur.append(i)
        cur_font, last_box = font, box
    if cur:
        runs.append(cur)

    out = []
    for run in runs:
        s = "".join(text[i] for i in run if i < len(text)).strip()
        if not s:
            continue
        fonts = {_font_name(tp, i) for i in run if i < len(text) and text[i].strip()}
        digits = sum(c.isdigit() for c in s)
        ratio = digits / len(s)
        boxes = [tp.get_charbox(i) for i in run if i < len(text) and text[i].strip()]
        if not boxes:
            continue
        height = max(x[3] for x in boxes) - min(x[1] for x in boxes)
        named = any(p in f for f in fonts for p in cfg.other_font_patterns)
        rule_font = named and len(s) >= cfg.other_min_chars and ratio >= cfg.other_digit_ratio
        rule_unnamed = (fonts == {""} and len(s) >= cfg.other_unnamed_min_chars
                        and ratio >= cfg.other_unnamed_digit_ratio and height >= cfg.other_unnamed_min_height_pt)
        if not (rule_font or rule_unnamed):
            continue
        l, b = min(x[0] for x in boxes), min(x[1] for x in boxes)
        r, t = max(x[2] for x in boxes), max(x[3] for x in boxes)
        poly = [user_to_frame(page, frame, l, t), user_to_frame(page, frame, r, t),
                user_to_frame(page, frame, r, b), user_to_frame(page, frame, l, b)]
        out.append({"type": "other", "poly_pt": [list(p) for p in poly], "font": sorted(fonts)[0] if fonts else "",
                    "chars": len(s)})
    return "checked", out
