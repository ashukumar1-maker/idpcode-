"""S7 (PII-M0-T09): hidden text, image-only pages and the text-layer gate boundary. Synthetic text only."""
from __future__ import annotations

import pypdfium2 as pdfium

from s10_pdf_variants import mini_pdf, text_op

IMG = b"q 200 0 0 200 50 100 cm /Im0 Do Q\n"


def _tp(content: bytes, **kw):
    return pdfium.PdfDocument(mini_pdf(content, **kw))[0].get_textpage()


def _counts(content: bytes, **kw) -> dict:
    tp = _tp(content, **kw)
    n = tp.count_chars()
    return {"count": n, "text": tp.get_text_range(0, n)}


def observe() -> dict:
    out = {}
    out["invisible_render_mode_3"] = _counts(text_op(20, 350, 12, "ACCT 12345 HIDDEN", render_mode=3))
    out["white_fill"] = _counts(text_op(20, 350, 12, "ACCT 12345 HIDDEN", fill="1 g"))
    out["image_only"] = _counts(IMG, image=True)
    out["image_plus_invisible_text"] = _counts(IMG + text_op(20, 350, 12, "ACCT 12345 HIDDEN", render_mode=3), image=True)
    out["blank_page"] = _counts(b"")
    out["twenty_chars_one_line"] = _counts(text_op(20, 350, 12, "ABCDEFGHIJKLMNOPQRST"))
    out["nineteen_chars_one_line"] = _counts(text_op(20, 350, 12, "ABCDEFGHIJKLMNOPQRS"))
    out["nineteen_non_space_in_twenty_chars"] = _counts(text_op(20, 350, 12, "ABCDEFGHI JKLMNOPQRS"))
    out["two_short_lines_9_plus_8"] = _counts(text_op(20, 350, 12, "ABCDEFGHI") + text_op(20, 330, 12, "ABCDEFGH"))
    out["spaces_only_20"] = _counts(text_op(20, 350, 12, " " * 20))
    return out
