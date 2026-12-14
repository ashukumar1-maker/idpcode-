"""Detection correctness on synthetic PDFs with known barcode positions (the only data automated tests use)."""
import pytest

from barcode_detector.config import Config
from barcode_detector.pipeline import detect
from pdfgen import Page, barcode_matrix, build_pdf, iou_xywh

CFG = Config(isolate=False)
IOU_MIN = 0.85   # PRD target for box tightness


def _bbox(det):
    b = det["bbox_pt"]
    return (b["x"], b["y"], b["width"], b["height"])


def _one(pdf, cfg=CFG):
    return detect(pdf, cfg)["pages"][0]["detections"]


def _place(fmt, text, x, y, w, h, mode="image", rotate=0, page_size=(522, 1008)):
    pg = Page(*page_size, rotate=rotate)
    m = barcode_matrix(fmt, text)
    if mode == "image":
        pg.image(m, x, y, w, h)
    else:
        pg.vector(m, x, y, w, h, linear=fmt in ("Code128", "Code39", "EAN13"))
    return build_pdf([pg]), (x, y, w, h)


@pytest.mark.parametrize("fmt,text,w,h,mode", [
    ("QRCode", "https://example.test/a", 90, 90, "image"),
    ("QRCode", "VECTOR-QR-1", 80, 80, "vector"),
    ("DataMatrix", "DM-SMALL-1", 36, 36, "image"),
    ("PDF417", "PDF417-TEST-0001", 200, 60, "image"),
    ("Code128", "ABC123456789", 220, 50, "image"),
    ("Code128", "VECTOR-128", 220, 50, "vector"),
    ("Code39", "CODE39TEST", 240, 50, "image"),
    ("Aztec", "AZTEC-1", 70, 70, "image"),
])
def test_known_position_is_found_with_tight_box(fmt, text, w, h, mode):
    pdf, expected = _place(fmt, text, 100, 300, w, h, mode)
    dets = [d for d in _one(pdf) if d["type"] != "other"]
    assert len(dets) == 1, [d["type"] for d in dets]
    d = dets[0]
    assert d["decoded"] and d["text"] == text
    assert iou_xywh(_bbox(d), expected) >= IOU_MIN
    assert d["page"] == 1 and len(d["polygon_pt"]) == 4


def test_small_datamatrix_at_page_margin():
    pdf, expected = _place("DataMatrix", "MARGIN-18", 3, 720, 18, 18, "image")
    dets = _one(pdf)
    assert len(dets) == 1 and dets[0]["decoded"]
    assert iou_xywh(_bbox(dets[0]), expected) >= IOU_MIN


def test_large_barcode():
    pdf, expected = _place("QRCode", "LARGE", 40, 200, 420, 420, "image")
    dets = _one(pdf)
    assert len(dets) == 1 and dets[0]["decoded"]
    assert iou_xywh(_bbox(dets[0]), expected) >= IOU_MIN


def test_two_distinct_adjacent_codes_are_not_merged_and_not_duplicated():
    pg = Page()
    pg.image(barcode_matrix("QRCode", "LEFT-CODE"), 100, 300, 80, 80)
    pg.image(barcode_matrix("QRCode", "RIGHT-CODE"), 200, 300, 80, 80)
    dets = _one(build_pdf([pg]))
    assert sorted(d["text"] for d in dets) == ["LEFT-CODE", "RIGHT-CODE"]


def test_multiple_pages_report_page_numbers():
    p1, p2, p3 = Page(), Page(), Page()
    p1.image(barcode_matrix("QRCode", "ONE"), 50, 50, 80, 80)
    p3.image(barcode_matrix("Code128", "THREE"), 60, 400, 200, 50)
    r = detect(build_pdf([p1, p2, p3]), CFG)
    assert [p["page"] for p in r["pages"]] == [1, 2, 3]
    assert [len(p["detections"]) for p in r["pages"]] == [1, 0, 1]
    assert all(p["status"] == "ok" for p in r["pages"]) and r["complete"]


@pytest.mark.parametrize("rotate", [90, 180, 270])
def test_rotated_page_coordinates_are_in_the_visible_frame(rotate):
    # The page is drawn with a QR at a known place in the UNROTATED page; the visible frame is rotated.
    pg = Page(522, 1008, rotate=rotate)
    pg.image(barcode_matrix("QRCode", "ROTATED"), 100, 200, 80, 80)
    r = detect(build_pdf([pg]), CFG)["pages"][0]
    d = r["detections"][0]
    W, H = (1008, 522) if rotate in (90, 270) else (522, 1008)
    assert (r["width_pt"], r["height_pt"]) == (W, H)
    x, y, w, h = _bbox(d)
    expect = {90: (1008 - 200 - 80, 100), 180: (522 - 100 - 80, 1008 - 200 - 80), 270: (200, 522 - 100 - 80)}[rotate]
    assert abs(x - expect[0]) < 2 and abs(y - expect[1]) < 2 and abs(w - 80) < 2 and abs(h - 80) < 2


def test_blank_page_has_no_detections_but_is_ok():
    r = detect(build_pdf([Page()]), CFG)["pages"][0]
    assert r["status"] == "ok" and r["detections"] == []


def test_text_does_not_create_false_detections():
    pg = Page()
    for i in range(40):
        pg.text(40, 40 + i * 20, 10, "Statement closing date 12/31/2025 minimum payment due 25.00 account summary")
    assert _one(build_pdf([pg])) == []


def test_pdf417_is_found_even_when_a_qr_code_shares_its_columns():
    # zxing-cpp's full-page PDF417 read fails when another symbol sits in the same columns; the strip pass fixes it
    pg = Page()
    pg.image(barcode_matrix("QRCode", "ABOVE-QR"), 60, 250, 90, 90)
    pg.image(barcode_matrix("PDF417", "SYNTH-PDF417-123"), 60, 400, 220, 66)
    dets = _one(build_pdf([pg]))
    assert sorted(d["type"] for d in dets) == ["pdf417", "qr"]
    p417 = next(d for d in dets if d["type"] == "pdf417")
    assert iou_xywh(_bbox(p417), (60, 400, 220, 66)) >= IOU_MIN


def test_nothing_is_marked_on_blank_or_grey_artwork():
    # a blank area, a mid-grey block and a grey checkerboard must never produce a mark
    import numpy as np
    pg = Page()
    pg.image(np.full((40, 40), 255, np.uint8), 100, 200, 60, 60)                      # white
    pg.image(np.full((40, 40), 150, np.uint8), 200, 200, 60, 60)                      # grey block
    chk = (np.indices((16, 16)).sum(axis=0) % 2 * 255).astype(np.uint8)
    chk = np.where(chk > 0, 190, 120).astype(np.uint8)                                 # low-contrast pattern
    pg.image(chk, 300, 200, 14, 14)
    assert _one(build_pdf([pg])) == []


def test_invisible_text_line_is_not_marked():
    # numeric OCR-font text drawn in white (invisible) must not produce a mark over a blank area
    pg = Page()
    for i in range(6):
        pg.text(40, 60 + i * 14, 10, "Statement text line that fills the text layer for the page")
    pg.ops.append("1 g")                                  # white fill: text is there but cannot be seen
    pg.text(100, 700, 12, "0123456789 0123456789 0123", font="OCRB")
    p = detect(build_pdf([pg]), CFG)["pages"][0]
    assert p["other_lines"] == "checked" and [d for d in p["detections"] if d["type"] == "other"] == []


def test_damaged_barcode_is_still_reported_as_found_but_not_readable():
    import numpy as np
    m = barcode_matrix("Code128", "DAMAGED-128").copy()
    cols = m.shape[1]
    m[:, cols // 3: cols // 3 + 6] = 255 - m[:, cols // 3: cols // 3 + 6]          # invert some bars: checksum fails
    pg = Page()
    pg.image(np.repeat(m[:1], 40, axis=0), 100, 300, 240, 60)
    dets = _one(build_pdf([pg]))
    assert len(dets) == 1 and dets[0]["decoded"] is False and dets[0]["type"] != "other"
    assert iou_xywh(_bbox(dets[0]), (100, 300, 240, 60)) >= IOU_MIN
