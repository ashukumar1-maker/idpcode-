"""S13 (PII-M0-T12): indicative Windows cost of text extraction versus find_other_lines. Synthetic text only.
Numbers are indicative; Linux (Flex) is authoritative (AD-29)."""
from __future__ import annotations

import time

import pypdfium2 as pdfium

from barcode_detector.config import Config
from barcode_detector.geometry import Frame
from barcode_detector.other_lines import find_other_lines
from s10_pdf_variants import mini_pdf, text_op

_LINE = "Statement 0123456789 line of ordinary filler text for the cost measure "   # 72 chars


def _page(total_chars: int):
    per_line = 1000
    lines = max(1, total_chars // per_line)
    body = (_LINE * 15)[:per_line]
    content = b"".join(text_op(20, 14390 - i * 12, 10, body) for i in range(lines))
    return pdfium.PdfDocument(mini_pdf(content, media=(14400, 14400)))[0]


def _t(fn):
    t0 = time.perf_counter()
    r = fn()
    return r, round(time.perf_counter() - t0, 4)


def measure(sizes=(5_000, 50_000, 200_000)) -> list[dict]:
    rows = []
    for size in sizes:
        page = _page(size)
        tp = page.get_textpage()
        n, t_count = _t(tp.count_chars)
        text, t_text = _t(lambda: tp.get_text_range(0, n))
        _, t_boxes = _t(lambda: [tp.get_charbox(i) for i in range(100)])
        w, h = page.get_size()
        frame = Frame(width_pt=float(w), height_pt=float(h), raster_w=int(w), raster_h=int(h))
        (status, _), t_other = _t(lambda: find_other_lines(page, frame, Config(isolate=False)))
        rows.append({"target_chars": size, "count": n, "text_len": len(text), "count_chars_s": t_count,
                     "get_text_range_s": t_text, "charbox_x100_s": t_boxes, "find_other_lines_s": t_other,
                     "other_status": status})
    return rows
