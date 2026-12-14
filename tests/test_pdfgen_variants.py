import hashlib

import pypdfium2 as pdfium

from pdfgen import Page, barcode_matrix, build_pdf

# SHA-256 of this fixed build, computed with the pdfgen that existed before the crop box and hidden text were added.
PINNED_DEFAULT_BUILD = "7cf917b24f5ea414200bbd3b1100ba47edea4003b49149d21fe174d2884c9256"


def _fixed_build() -> bytes:
    p = Page()
    p.text(40, 60, 10, "Fixed pin line 123")
    p.image(barcode_matrix("QRCode", "PIN"), 100, 300, 90, 90)
    q = Page(300, 400, rotate=90)
    q.text(20, 20, 12, "Second page")
    return build_pdf([p, q])


def test_default_pages_have_no_cropbox_and_output_is_unchanged():
    data = _fixed_build()
    assert hashlib.sha256(data).hexdigest() == PINNED_DEFAULT_BUILD
    assert b"/CropBox" not in data


def test_crop_box_sets_the_visible_size_in_pdfium():
    pg = Page(300, 400, crop=(20, 30, 240, 350))
    pg.text(40, 60, 10, "cropped page text")
    pdf = pdfium.PdfDocument(build_pdf([pg]))
    assert tuple(round(v) for v in pdf[0].get_size()) == (240, 350)


def test_cropped_and_rotated_page_swaps_the_visible_size():
    pg = Page(300, 400, rotate=90, crop=(20, 30, 240, 350))
    pdf = pdfium.PdfDocument(build_pdf([pg]))
    assert tuple(round(v) for v in pdf[0].get_size()) == (350, 240)


def test_hidden_text_uses_render_mode_3_and_is_in_the_text_layer():
    pg = Page()
    pg.hidden_text(40, 60, 12, "Hidden words in the invisible layer")
    data = build_pdf([pg])
    assert b"3 Tr" in data
    tp = pdfium.PdfDocument(data)[0].get_textpage()
    assert "Hidden words" in tp.get_text_range(0, tp.count_chars())
