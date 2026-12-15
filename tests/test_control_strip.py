"""Control-strip detector (control_strip.py): digital text-layer verification + pixel-tight ink boxes, the image-only
fallback for scanned pages, the switches, and that no strip text ever leaves the module. Synthetic documents only."""
import numpy as np
import pypdfium2 as pdfium

from barcode_detector.config import Config
from barcode_detector.control_strip import verify_strip_from_pdf_words, WordBox
from barcode_detector.pipeline import detect
from pdfgen import Page, barcode_matrix, build_pdf

CFG = Config(isolate=False)
STRIP = [(20, 30, 7, "0000001 FIS33339 C 2"), (180, 30, 7, "N  Z  18  26/06/18"), (270, 30, 7, "Page 1 of 2"),
         (340, 30, 7, "06272  MA MA  78611  16910000020007861101")]
SUB = (20, 38, 7, "0474")


def _page(*rows, body=True, qr=True):
    pg = Page()
    for r in rows:
        pg.text(*r)
    if body:
        pg.text(60, 134, 10, "SAMPLE CUSTOMER")
        for i in range(8):
            pg.text(60, 250 + i * 16, 10, "This is synthetic statement text used to test the detector. Balance 123.45")
    if qr:
        pg.image(barcode_matrix("QRCode", "SAMPLE-QR-123"), 400, 110, 80, 80)
    return pg


def _strip(res, page=0):
    return [d for d in res["pages"][page]["detections"] if d["source"] == "control_strip"]


def test_digital_strip_is_boxed_per_token_with_the_sub_code_and_barcodes_are_kept():
    res = detect(build_pdf([_page(*STRIP, SUB)]), CFG)
    boxes = _strip(res)
    assert len(boxes) >= 10
    assert all(d["type"] == "other" and d["decoded"] is False and d["text"] is None and d["text_b64"] is None
               for d in boxes)
    row = [d for d in boxes if d["bbox_pt"]["y"] < 37]
    sub = [d for d in boxes if d["bbox_pt"]["y"] >= 37]
    assert min(d["bbox_pt"]["x"] for d in row) < 22 and max(d["bbox_pt"]["x"] + d["bbox_pt"]["width"] for d in row) > 480
    assert len(sub) == 1 and 18 <= sub[0]["bbox_pt"]["x"] <= 22                          # '0474' under the strip
    assert all(d["bbox_pt"]["height"] < 9 for d in boxes)                                 # tight, not padded
    assert [d["type"] for d in res["pages"][0]["detections"] if d["source"] != "control_strip"] == ["qr"]


def test_strip_style_gives_one_box_for_the_row_and_one_for_the_sub_code():
    boxes = _strip(detect(build_pdf([_page(*STRIP, SUB)]), Config(isolate=False, control_strip_box_style="strip")))
    assert len(boxes) == 2
    row = min(boxes, key=lambda d: d["bbox_pt"]["y"])
    assert row["bbox_pt"]["x"] < 22 and row["bbox_pt"]["width"] > 460


def test_short_rows_and_body_text_are_not_a_strip():
    pdf = build_pdf([_page((60, 120, 8, "78611 BEX Z 16926 C"), (40, 60, 10, "Page 1 of 2"),
                           (40, 80, 10, "Account 1234567 statement 26/06/18 reference 12345678901234567890"))])
    assert _strip(detect(pdf, CFG)) == []


def test_exclusion_phrases_suppress_the_text_layer_match():
    words = [WordBox("0000001", 20, 30, 50, 37), WordBox("FIS33339", 52, 30, 80, 37), WordBox("26/06/18", 200, 30, 230, 37),
             WordBox("Statement", 240, 30, 280, 37), WordBox("Date:", 282, 30, 300, 37),
             WordBox("16910000020007861101", 420, 30, 500, 37)]
    assert verify_strip_from_pdf_words(words, 522, 1008)["strip_found"] is False
    words[3], words[4] = WordBox("Page", 240, 30, 260, 37), WordBox("1 of 2", 262, 30, 290, 37)
    assert verify_strip_from_pdf_words(words, 522, 1008)["strip_found"] is True


def test_switches_turn_the_detector_off():
    pdf = build_pdf([_page(*STRIP, SUB)])
    assert _strip(detect(pdf, Config(isolate=False, control_strip=False))) == []


def test_scanned_page_strip_is_found_from_ink_only_and_can_be_turned_off():
    digital = build_pdf([_page(*STRIP, SUB, qr=False)])
    page = pdfium.PdfDocument(digital)[0]
    w_pt, h_pt = page.get_size()
    img = page.render(scale=200 / 72, grayscale=True).to_numpy()
    img = np.ascontiguousarray(img if img.ndim == 2 else img[:, :, 0])
    scan = Page()
    scan.image(img, 0, 0, w_pt, h_pt)                     # image only: no text layer at all
    pdf = build_pdf([scan])
    res = detect(pdf, CFG)
    assert res["pages"][0]["other_lines"] == "not_available"
    boxes = _strip(res)
    assert boxes and all(d["text"] is None for d in boxes)
    assert min(d["bbox_pt"]["y"] for d in boxes) < 40 and max(d["bbox_pt"]["x"] + d["bbox_pt"]["width"] for d in boxes) > 480
    assert _strip(detect(pdf, Config(isolate=False, control_strip=False))) == []


def test_env_settings_reach_the_config(monkeypatch):
    monkeypatch.setenv("BD_CONTROL_STRIP", "0")
    monkeypatch.setenv("BD_CONTROL_STRIP_CV_FALLBACK", "0")
    monkeypatch.setenv("BD_CONTROL_STRIP_BOX_STYLE", "Strip")
    c = Config.from_env()
    assert c.control_strip is False and c.control_strip_cv_fallback is False and c.control_strip_box_style == "strip"


def test_isolated_worker_returns_the_same_strip_boxes():
    from barcode_detector.isolation import detect_isolated
    pdf = build_pdf([_page(*STRIP, SUB)])
    assert len(_strip(detect_isolated(pdf, Config(isolate=True)))) == len(_strip(detect(pdf, CFG)))
