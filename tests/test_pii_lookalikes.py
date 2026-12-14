import pypdfium2 as pdfium

from barcode_detector.pii import validators as v
from pii_lookalikes import ABA_FAIL, IBAN_FAIL, LOOKALIKE_LINES, LUHN_FAIL, lookalike_pdf


def test_no_lookalike_value_passes_a_checksum_it_is_meant_to_fail():
    assert not any(v.luhn(x) for x in LUHN_FAIL)
    assert not any(v.aba(x) for x in ABA_FAIL)
    assert not any(v.iban(x) for x in IBAN_FAIL)


def test_lookalike_documents_cover_the_required_shapes():
    text = "\n".join(LOOKALIKE_LINES)
    for needle in ["12/31/2025", "$12,345.67", "Invoice", "12345.67", "1234567890123", "v10.2.1234", "Version",
                   "Tracking", "Balance", "Zip-like"]:
        assert needle in text
    assert any(line.startswith("Card ") for line in LOOKALIKE_LINES)


def test_every_lookalike_page_has_a_usable_text_layer():
    pdf = pdfium.PdfDocument(lookalike_pdf())
    assert len(pdf) == -(-len(LOOKALIKE_LINES) // 20)
    assert all(pdf[i].get_textpage().count_chars() >= 20 for i in range(len(pdf)))
