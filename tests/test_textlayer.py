import pypdfium2 as pdfium
import pytest

from barcode_detector import textlayer
from barcode_detector.config import Config
from barcode_detector.geometry import Frame
from barcode_detector.other_lines import find_other_lines
from barcode_detector.pii.errors import PiiLimitExceeded
from barcode_detector.textlayer import PdfiumTextLayer, TextLayer, select_text_layer, text_layer_usable
from pdfgen import Page, build_pdf
from pii_metrics import expected_box, iou_xywh

CFG = Config(isolate=False)


def _page(*lines, w=522, h=1008, size=12, rotate=0):
    pg = Page(w, h, rotate=rotate)
    for i, line in enumerate(lines):
        pg.text(72, 100 + i * 24, size, line)
    return pdfium.PdfDocument(build_pdf([pg]))[0]


def _frame(page):
    w, h = page.get_size()
    return Frame(w, h, int(w), int(h))


class SpyText:
    """Delegates to a real textpage and records every call."""

    def __init__(self, tp):
        self.tp, self.calls, self.boxes = tp, [], []

    def count_chars(self):
        self.calls.append("count_chars")
        return self.tp.count_chars()

    def get_text_range(self, a, b):
        self.calls.append("get_text_range")
        return self.tp.get_text_range(a, b)

    def get_charbox(self, i):
        self.boxes.append(i)
        return self.tp.get_charbox(i)


class SpyPage:
    def __init__(self, page, spy):
        self._page, self.spy = page, spy
        self.raw = page.raw

    def get_textpage(self):
        return self.spy


def test_text_layer_usable_boundary():
    assert not text_layer_usable(19, CFG) and text_layer_usable(20, CFG)
    assert text_layer_usable(5, Config(text_layer_min_chars=5))


def test_port_has_exactly_usable_text_lines_polygon():
    assert {n for n in vars(TextLayer) if not n.startswith("_")} == {"usable", "text", "lines", "polygon"}


def test_select_text_layer_returns_none_for_a_blank_page_and_a_layer_for_a_text_page():
    blank = pdfium.PdfDocument(build_pdf([Page()]))[0]
    assert select_text_layer(blank, _frame(blank), CFG) is None
    page = _page("Account Number: 123456789012")
    layer = select_text_layer(page, _frame(page), CFG)
    assert isinstance(layer, PdfiumTextLayer) and layer.usable and "Account Number" in layer.text


def test_text_is_read_once():
    page = _page("Account Number: 123456789012", "second line of the page")
    spy = SpyText(page.get_textpage())
    layer = select_text_layer(SpyPage(page, spy), _frame(page), CFG)
    layer.lines, layer.text, layer.lines
    assert spy.calls == ["count_chars", "get_text_range"]


def test_lines_split_at_cr_lf_and_crlf_as_one_separator():
    page = _page("first line here", "second line here", "third")
    layer = select_text_layer(page, _frame(page), CFG)
    assert [layer.text[a:b] for a, b in layer.lines] == ["first line here", "second line here", "third"]
    # synthetic text with every separator style
    fake = _LayerWithText("ab\r\ncd\ref\ngh\r\n\r\nij")
    assert [fake.text[a:b] for a, b in fake.lines] == ["ab", "cd", "ef", "gh", "ij"]


def test_empty_lines_are_skipped_and_ranges_index_the_text():
    fake = _LayerWithText("\r\n\r\nabc\r\n\r\n")
    assert fake.lines == [(4, 7)] and fake.text[4:7] == "abc"
    assert _LayerWithText("").lines == []


def test_text_is_not_modified():
    page = _page("Tab\tand  double  spaces", "caf\u00e9 \u2013 dash")
    layer = select_text_layer(page, _frame(page), CFG)
    tp = page.get_textpage()
    assert layer.text == tp.get_text_range(0, tp.count_chars())


class _Box:
    def __init__(self, boxes):
        self.boxes = boxes

    def count_chars(self):
        return len(self.boxes)

    def get_text_range(self, a, b):
        return ""

    def get_charbox(self, i):
        return self.boxes[i]


def _LayerWithText(text, boxes=None, page=None):
    """A PdfiumTextLayer over a canned text and boxes (page only supplies the coordinate transform)."""
    page = page or pdfium.PdfDocument(build_pdf([Page(522, 1008)]))[0]
    tp = _Box(boxes if boxes is not None else [(0, 0, 0, 0)] * len(text))
    tp.get_text_range = lambda a, b: text[a:b]
    return PdfiumTextLayer(page, _frame(page), tp, tp.count_chars(), CFG)


def test_char_boxes_are_fetched_only_for_non_blank_characters_in_the_span():
    page = _page("Account Number: 123456789012")
    spy = SpyText(page.get_textpage())
    layer = select_text_layer(SpyPage(page, spy), _frame(page), CFG)
    start = layer.text.index("123456789012")
    assert layer.polygon(start, start + 12) is not None
    assert spy.boxes == list(range(start, start + 12))
    spy.boxes.clear()
    s2 = layer.text.index("Account Number")
    layer.polygon(s2, s2 + 14)                      # includes one space: it must not be fetched
    assert len(spy.boxes) == 13


def test_polygon_has_four_clockwise_points_in_page_points_top_left_origin():
    page = _page("Account Number: 123456789012")
    layer = select_text_layer(page, _frame(page), CFG)
    start = layer.text.index("123456789012")
    poly = layer.polygon(start, start + 12)
    assert len(poly) == 4 and all(len(p) == 2 for p in poly)
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = poly
    assert x0 < x1 and y0 == y1 and x2 == x1 and y2 > y1 and x3 == x0 and y3 == y2      # TL, TR, BR, BL
    assert all(round(c, 2) == c for p in poly for c in p)


def test_span_of_blanks_returns_none():
    layer = _LayerWithText("a   b", boxes=[(10, 10, 20, 20), (0, 0, 5, 0.01), (0, 0, 5, 0.01), (0, 0, 5, 0.01),
                                          (30, 10, 40, 20)])
    assert layer.polygon(1, 4) is None
    assert layer.polygon(0, 0) is None
    tiny = _LayerWithText("ab", boxes=[(10, 10, 20, 10.04), (30, 10, 40, 10.049)])   # height <= 0.05 pt is blank
    assert tiny.polygon(0, 2) is None


def test_span_whose_boxes_jump_more_than_0_6_char_heights_returns_none():
    jump = _LayerWithText("ab", boxes=[(10, 100, 20, 110), (22, 107, 32, 117)])     # bottom moves 7 on height 10
    assert jump.polygon(0, 2) is None
    ok = _LayerWithText("ab", boxes=[(10, 100, 20, 110), (22, 105, 32, 115)])       # 5 on height 10 = 0.5
    assert ok.polygon(0, 2) is not None


def test_unrotated_polygon_iou_with_generator_box_is_at_least_0_85():
    text = "Account Number: 123456789012"
    page = _page(text)
    layer = select_text_layer(page, _frame(page), CFG)
    start = layer.text.index("123456789012")
    poly = layer.polygon(start, start + 12)
    got = (poly[0][0], poly[0][1], poly[2][0] - poly[0][0], poly[2][1] - poly[0][1])
    ex = expected_box(72, 100, 12, text, text.index("1234"), len(text))
    assert iou_xywh(got, (ex[0], ex[1], ex[2] - ex[0], ex[3] - ex[1])) >= 0.85


def test_non_bmp_text_keeps_indices_aligned_with_pdfium_characters():
    text = "a\U0001F600b 1234"          # the emoji is two UTF-16 units in pdfium: 9 units for 8 code points
    boxes = [(0, 0, 5, 10), (5, 0, 6, 0.01), (6, 0, 7, 0.01), (7, 0, 12, 10), (12, 0, 14, 0.01), (14, 0, 20, 10),
             (20, 0, 26, 10), (26, 0, 32, 10), (32, 0, 38, 10)]
    layer = _LayerWithText(text, boxes=boxes)
    poly = layer.polygon(4, 8)
    assert poly is not None and poly[0][0] == pytest.approx(14, abs=0.2) and poly[1][0] == pytest.approx(38, abs=0.2)
    assert layer.polygon(1, 2) is None        # the emoji's own boxes are degenerate


def test_other_lines_and_textlayer_share_one_gate(monkeypatch):
    page = pdfium.PdfDocument(build_pdf([_blank_with_text()]))[0]
    frame = _frame(page)
    assert select_text_layer(page, frame, CFG) is not None
    assert find_other_lines(page, frame, CFG)[0] == "checked"
    monkeypatch.setattr(textlayer, "text_layer_usable", lambda count, cfg: False)
    assert select_text_layer(page, frame, CFG) is None
    assert find_other_lines(page, frame, CFG) == ("not_available", [])


def _blank_with_text():
    pg = Page()
    for i in range(3):
        pg.text(40, 60 + i * 14, 10, "Statement text line that fills the text layer for the page")
    return pg


def test_page_over_the_char_cap_raises_before_the_text_is_read():
    page = _page("Account Number: 123456789012")
    spy = SpyText(page.get_textpage())
    with pytest.raises(PiiLimitExceeded):
        select_text_layer(SpyPage(page, spy), _frame(page), Config(pii_max_page_chars=10))
    assert spy.calls == ["count_chars"]
