from barcode_detector.config import Config
from barcode_detector.pipeline import detect
from pdfgen import Page, build_pdf

CFG = Config(isolate=False)


def _others(pdf):
    p = detect(pdf, CFG)["pages"][0]
    return p["other_lines"], [d for d in p["detections"] if d["type"] == "other"]


def test_ocr_font_digit_line_is_reported_as_other_with_tight_box():
    pg = Page()
    for i in range(6):
        pg.text(40, 60 + i * 14, 10, "Statement text line that fills the text layer for the page")
    pg.text(100, 700, 12, "0123456789 0123456789 0123", font="OCRB")
    status, others = _others(build_pdf([pg]))
    assert status == "checked" and len(others) == 1
    b = others[0]["bbox_pt"]
    assert 95 <= b["x"] <= 105 and 690 <= b["y"] <= 705 and b["width"] > 100 and others[0]["decoded"] is False


def test_ordinary_text_and_numbers_are_not_other():
    pg = Page()
    for i in range(6):
        pg.text(40, 60 + i * 14, 10, "Total due 1234.56 on 12/31/2025 account ending 4321 thank you for your payment")
    assert _others(build_pdf([pg]))[1] == []


def test_page_without_text_layer_reports_not_available():
    pg = Page()
    status, others = _others(build_pdf([pg]))
    assert status == "not_available" and others == []
