"""S2 (PII-M0-T07): pdfium character boxes versus Helvetica metrics, to fix an honest expected-box convention
(the generator's box must never come from the detector). Synthetic text only."""
from __future__ import annotations

import pypdfium2 as pdfium

from s10_pdf_variants import mini_pdf, text_op

# Adobe Core-14 Helvetica advance widths (AFM, 1/1000 em), ASCII 32..126
_W = {" ": 278, "!": 278, '"': 355, "#": 556, "$": 556, "%": 889, "&": 667, "'": 191, "(": 333, ")": 333, "*": 389,
      "+": 584, ",": 278, "-": 333, ".": 278, "/": 278, ":": 278, ";": 278, "<": 584, "=": 584, ">": 584, "?": 556,
      "@": 1015, "[": 278, "\\": 278, "]": 278, "^": 469, "_": 556, "`": 333, "{": 334, "|": 260, "}": 334, "~": 584}
_W.update({c: 556 for c in "0123456789"})
_W.update(dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                   [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611,
                    722, 667, 944, 667, 667, 611])))
_W.update(dict(zip("abcdefghijklmnopqrstuvwxyz",
                   [556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278,
                    556, 500, 722, 500, 500, 500])))
CAP, DESC = 0.718, 0.207            # Helvetica AFM CapHeight/Ascender 718, Descender -207
_DESCENDERS = set("gjpqy,;_()[]{}|@/\\")

SAMPLES = ["4111 1111 1111 1111", "jane.doe@example.test", "(555) 123-4567", "Account 123456789", "12345 Main Street"]


def advance(s: str, size: float) -> float:
    return sum(_W[c] for c in s) * size / 1000.0


def expected_box(x: float, baseline: float, size: float, s: str, descender_aware: bool) -> tuple[float, float, float, float]:
    """(x0, y0, x1, y1) in user space. y0 drops below the baseline only when the convention is descender aware."""
    low = -DESC * size if descender_aware and any(c in _DESCENDERS for c in s) else 0.0
    return (x, baseline + low, x + advance(s, size), baseline + CAP * size)


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def pdfium_union(s: str, size: float, x: float = 40.0, baseline: float = 200.0):
    tp = pdfium.PdfDocument(mini_pdf(text_op(x, baseline, size, s), media=(400, 300)))[0].get_textpage()
    boxes = [tp.get_charbox(i) for i in range(tp.count_chars()) if tp.get_text_range(i, 1).strip()]
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def measure() -> dict:
    """IoU of the AFM-derived expected box with the pdfium union box, per sample, size and convention."""
    rows = []
    for size in (8, 10, 12, 18):
        for s in SAMPLES:
            actual = pdfium_union(s, size)
            for aware in (False, True):
                e = expected_box(40.0, 200.0, size, s, aware)
                rows.append({"size": size, "descender_aware": aware, "iou": round(_iou(e, actual), 3),
                             "width_ratio": round((e[2] - e[0]) / (actual[2] - actual[0]), 3),
                             "height_ratio": round((e[3] - e[1]) / (actual[3] - actual[1]), 3)})
    return {"rows": rows,
            "min_iou_cap_only": min(r["iou"] for r in rows if not r["descender_aware"]),
            "min_iou_descender_aware": min(r["iou"] for r in rows if r["descender_aware"])}
