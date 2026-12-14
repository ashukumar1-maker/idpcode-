"""Independent expected-box helper for synthetic PDFs (no detector code is imported).

Widths are the public Adobe Core-14 Helvetica AFM advances (ASCII 32 to 126, 1000 units per em). Box convention
(DR-004, S2): pdfium reports glyph ink boxes; top = baseline + 0.718 * size (cap height), bottom = baseline, or
baseline - 0.207 * size when the text contains a descender glyph. Coordinates are top-left origin points.
"""
from __future__ import annotations

_CHARS = (" !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~")
_WIDTHS = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
           556, 556, 556, 556, 556, 556, 556, 556, 556, 556,
           278, 278, 584, 584, 584, 556, 1015,
           667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722,
           667, 944, 667, 667, 611,
           278, 278, 278, 469, 556, 333,
           556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556,
           500, 722, 500, 500, 500,
           334, 260, 334, 584]
HELVETICA = dict(zip(_CHARS, _WIDTHS))
DESCENDERS = frozenset("gjpqy,;_()[]{}|@")     # "/" and "\" measured with a descent of 0.01 em only: not listed (DR-004 listed them)
CAP = 0.718
DESC = 0.207


def text_width(s: str, size: float) -> float:
    return sum(HELVETICA[c] for c in s) * size / 1000.0


def expected_box(x: float, y: float, size: float, s: str, start: int = 0, end: int | None = None):
    """(x0, y0, x1, y1) top-left box of s[start:end] drawn with Page.text(x, y, size, s)."""
    end = len(s) if end is None else end
    sub = s[start:end]
    baseline = y + size
    x0 = x + text_width(s[:start], size)
    top = baseline - CAP * size
    bottom = baseline + (DESC * size if DESCENDERS & set(sub) else 0.0)
    return (x0, top, x0 + text_width(sub, size), bottom)


def rotate_box(box, width: float, height: float, rotate: int):
    """Unrotated top-left box on a width x height page -> top-left box of the rotated visible frame."""
    x0, y0, x1, y1 = box
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if rotate == 0:
        pts = corners
    elif rotate == 90:
        pts = [(height - y, x) for x, y in corners]
    elif rotate == 180:
        pts = [(width - x, height - y) for x, y in corners]
    elif rotate == 270:
        pts = [(y, width - x) for x, y in corners]
    else:
        raise ValueError("rotate")
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def frame_box(box, width: float, height: float, rotate: int = 0, crop=None):
    """Expected (x, y, w, h) in the visible frame (after the crop box and /Rotate)."""
    if crop:
        cx, cy, cw, ch = crop
        box = (box[0] - cx, box[1] - cy, box[2] - cx, box[3] - cy)
        width, height = cw, ch
    x0, y0, x1, y1 = rotate_box(box, width, height, rotate)
    return (x0, y0, x1 - x0, y1 - y0)


def iou_xywh(a, b) -> float:
    ix = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0
