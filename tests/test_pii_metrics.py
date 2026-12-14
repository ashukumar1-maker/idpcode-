import pypdfium2 as pdfium
import pytest

from pdfgen import Page, build_pdf
from pii_metrics import CAP, DESC, HELVETICA, expected_box, frame_box, iou_xywh, rotate_box, text_width


def test_width_table_covers_ascii_32_to_126():
    assert len(HELVETICA) == 95 and set(HELVETICA) == {chr(i) for i in range(32, 127)}


def test_widths_for_known_strings():
    assert text_width("iiii", 10) < text_width("WWWW", 10)
    assert text_width("0123456789", 10) == pytest.approx(55.6)
    assert text_width("Hello", 12) == pytest.approx((722 + 556 + 222 + 222 + 556) * 12 / 1000)


def test_expected_box_matches_the_convention_chosen_in_DR_004():
    x0, top, x1, bottom = expected_box(100, 200, 10, "1234")
    assert (x0, round(top, 3), round(x1, 3), bottom) == (100, round(210 - CAP * 10, 3), round(100 + 22.24, 3), 210)
    assert expected_box(100, 200, 10, "1g4")[3] == pytest.approx(210 + DESC * 10)   # descender glyph lowers the bottom
    assert expected_box(100, 200, 10, "01/31")[3] == 210                            # a slash measured no real descent
    sub = expected_box(100, 200, 10, "ab 1234", 3, 7)
    assert sub[0] == pytest.approx(100 + text_width("ab ", 10)) and sub[2] == pytest.approx(sub[0] + 22.24)


def test_rotate_box_for_0_90_180_270_matches_hand_computed_corners():
    box = (10, 20, 50, 30)                     # on a 200 x 100 page
    assert rotate_box(box, 200, 100, 0) == box
    assert rotate_box(box, 200, 100, 90) == (70, 10, 80, 50)       # (H - y, x)
    assert rotate_box(box, 200, 100, 180) == (150, 70, 190, 80)    # (W - x, H - y)
    assert rotate_box(box, 200, 100, 270) == (20, 150, 30, 190)    # (y, W - x)


def test_frame_box_applies_the_crop_origin_before_rotation():
    assert frame_box((60, 70, 100, 80), 300, 400, 0, (50, 60, 200, 300)) == (10, 10, 40, 10)
    x, y, w, h = frame_box((60, 70, 100, 80), 300, 400, 90, (50, 60, 200, 300))
    assert (x, y, w, h) == (300 - 20, 10, 10, 40)


def test_expected_box_is_within_tolerance_of_pdfium_for_one_line():
    for size, text in [(10, "Account 123456789"), (12, "jane.doe@example.test"), (18, "4111 1111 1111 1111")]:
        pg = Page()
        pg.text(72, 100, size, text)
        page = pdfium.PdfDocument(build_pdf([pg]))[0]
        tp = page.get_textpage()
        boxes = [tp.get_charbox(i) for i, ch in enumerate(tp.get_text_range(0, tp.count_chars())) if not ch.isspace()]
        x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        got = (x0, 1008 - y1, x1 - x0, y1 - y0)
        ex = expected_box(72, 100, size, text)
        want = (ex[0], ex[1], ex[2] - ex[0], ex[3] - ex[1])
        assert iou_xywh(got, want) >= 0.9, (size, text)
