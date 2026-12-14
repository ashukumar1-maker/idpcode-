"""S1 (PII-M0-T06): pdfium text index and character-box alignment. Synthetic text only; observations only."""
from __future__ import annotations

import pypdfium2 as pdfium

from s10_pdf_variants import mini_pdf, text_op


def _textpage(content: bytes, **kw):
    page = pdfium.PdfDocument(mini_pdf(content, **kw))[0]
    return page.get_textpage()


def observe() -> dict:
    out: dict = {}

    tp = _textpage(text_op(20, 350, 12, "Hello World ABC") + text_op(20, 330, 12, "Second line 123"))
    n = tp.count_chars()
    text = tp.get_text_range(0, n)
    out["generated_newline"] = {"count_equals_len": n == len(text), "separator": text[15:17].encode("unicode_escape").decode(),
                                "separator_boxes_zero_size": all(tp.get_charbox(i)[0] == tp.get_charbox(i)[2] for i in (15, 16))}
    space = tp.get_charbox(5)
    out["space_box_height_pt"] = round(space[3] - space[1], 3)
    letter = tp.get_charbox(0)
    out["letter_box_height_pt_size12"] = round(letter[3] - letter[1], 2)

    tp = _textpage(b"BT /F1 12 Tf 20 350 Td 14 TL (Line one) Tj T* (Line two) Tj ET\n")
    text = tp.get_text_range(0, tp.count_chars())
    out["tstar_separator"] = text[8:10].encode("unicode_escape").decode()

    tp = _textpage(text_op(20, 350, 12, "Hello") + text_op(160, 350, 12, "World"))
    text = tp.get_text_range(0, tp.count_chars())
    out["wide_gap_between_text_objects_inserts_space"] = text == "Hello World"

    tp = _textpage(text_op(20, 350, 12, "A\x01B\x02C\x03D"), tounicode=True)
    n = tp.count_chars()
    text = tp.get_text_range(0, n)
    out["special"] = {
        "count": n, "len": len(text),
        "code_points": [hex(ord(c)) for c in text],
        "non_bmp_shifts_index_by_one": n == len(text) + 1,
        "ligature_expands_to_two_chars_with_two_boxes": text[3:5] == "fi",
        "soft_hyphen_kept": "\u00ad" in text,
        "soft_hyphen_box_height_pt": round(tp.get_charbox(7)[3] - tp.get_charbox(7)[1], 3),
        "non_bmp_unit_boxes_height_pt": [round(tp.get_charbox(i)[3] - tp.get_charbox(i)[1], 3) for i in (1, 2)],
    }

    tp = _textpage(text_op(20, 350, 12, "A B\xa0C"))
    text = tp.get_text_range(0, tp.count_chars())
    out["nbsp_kept_as_u00a0"] = "\u00a0" in text
    return out
