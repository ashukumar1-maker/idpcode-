import pypdfium2 as pdfium

from pii_corpus import build_corpus
from pii_fakes import TYPES

CORPUS = build_corpus()


def _chars(pdf_bytes, page=0):
    tp = pdfium.PdfDocument(pdf_bytes)[page].get_textpage()
    return tp.count_chars()


def test_corpus_covers_all_14_types():
    assert {e.pii_type for d in CORPUS.values() for e in d.expected} == set(TYPES)
    assert all(f"type_{t}" in CORPUS for t in TYPES)


def test_each_document_has_a_usable_text_layer_and_known_expected_boxes():
    for t in TYPES:
        d = CORPUS[f"type_{t}"]
        assert _chars(d.pdf) >= 20 and len(d.expected) == 1 and d.expected[0].pii_type == t
        assert d.expected[0].box[2] > 0 and d.expected[0].box[3] > 0


def test_expected_boxes_lie_inside_the_page():
    for name, d in CORPUS.items():
        pdf = pdfium.PdfDocument(d.pdf)
        for e in d.expected:
            w, h = pdf[e.page - 1].get_size()
            x, y, bw, bh = e.box
            assert -0.5 <= x and -0.5 <= y and x + bw <= w + 0.5 and y + bh <= h + 0.5, name


def test_corpus_is_deterministic_and_in_memory():
    again = build_corpus()
    assert {k: v.pdf for k, v in again.items()} == {k: v.pdf for k, v in CORPUS.items()}
    assert all(isinstance(d.pdf, bytes) and d.pdf.startswith(b"%PDF") for d in CORPUS.values())


def test_rotated_90_180_270_documents_have_rotated_expected_boxes():
    base = {e.pii_type: e.box for e in CORPUS["all_types"].expected}
    for rot in (90, 180, 270):
        doc = CORPUS[f"rotated_{rot}"]
        w, h = pdfium.PdfDocument(doc.pdf)[0].get_size()
        assert (round(w), round(h)) == ((522, 1008) if rot == 180 else (1008, 522))
        for e in doc.expected:
            bw, bh = base[e.pii_type][2:]
            assert (round(e.box[2], 2), round(e.box[3], 2)) == ((round(bw, 2), round(bh, 2)) if rot == 180
                                                                else (round(bh, 2), round(bw, 2)))
        assert doc.expected[0].box != CORPUS["all_types"].expected[0].box


def test_cropped_document_expected_boxes_use_the_visible_frame():
    pdf = pdfium.PdfDocument(CORPUS["cropped"].pdf)
    assert tuple(round(v) for v in pdf[0].get_size()) == (450, 620)
    first, base = CORPUS["cropped"].expected[0], CORPUS["all_types"].expected[0]
    assert round(first.box[0], 2) == round(base.box[0] - 36, 2) and round(first.box[1], 2) == round(base.box[1] - 40, 2)


def test_image_only_page_has_no_text_layer():
    assert _chars(CORPUS["image_only"].pdf) == 0 and _chars(CORPUS["blank"].pdf) == 0
    assert CORPUS["image_only"].statuses == ("not_available",)


def test_multi_page_mixed_has_checked_not_available_checked_pages():
    d = CORPUS["multi_page"]
    assert d.statuses == ("checked", "not_available", "checked")
    pdf = pdfium.PdfDocument(d.pdf)
    assert [pdf[i].get_textpage().count_chars() >= 20 for i in range(3)] == [True, False, True]
    assert {e.page for e in d.expected} == {1, 3}


def test_premasked_document_exists():
    assert {e.pii_type: e.value for e in CORPUS["premasked"].expected} == {"account_number": "XXXX6789",
                                                                           "ssn_tax_id": "XXX-XX-6789"}


def test_hidden_text_document_exists():
    assert b"3 Tr" in CORPUS["hidden_text"].pdf and _chars(CORPUS["hidden_text"].pdf) >= 20


def test_page_below_the_gate_boundary_has_fewer_than_20_characters():
    assert 0 < _chars(CORPUS["low_text"].pdf) < 20
