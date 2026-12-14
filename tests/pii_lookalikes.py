"""PII-free look-alike set: values that resemble PII but must not be reported (false-positive measurement, SM-C4).
Every line is synthetic. Pages carry a usable text layer so false positives are measurable."""
from __future__ import annotations

from pdfgen import Page, build_pdf

LUHN_FAIL = ["4111 1111 1111 1112", "5500 0000 0000 0005", "1234 5678 9012 3456", "9999 9999 9999 9999"]
ABA_FAIL = ["987654321", "123456789", "555555555", "111222333"]
IBAN_FAIL = ["GB82 WEST 1234 5698 7654 33", "DE00 3704 0044 0532 0130 00"]

LOOKALIKE_LINES = (
    "Card " + LUHN_FAIL[0], "Order " + LUHN_FAIL[1], "Tracking " + LUHN_FAIL[2], "Serial " + LUHN_FAIL[3],
    "Tracking number " + ABA_FAIL[0], "Batch " + ABA_FAIL[1], "Lot " + ABA_FAIL[2], "Docket " + ABA_FAIL[3],
    "Invalid IBAN " + IBAN_FAIL[0], "Invalid IBAN " + IBAN_FAIL[1],
    "Total due 1234.56 on 12/31/2025", "Balance $12,345.67 as of 01/31/2025", "Statement period 01/01/2025 - 01/31/2025",
    "Payment of 12345.67 received", "Interest rate 4.25 percent APR", "Amount 1,234,567",
    "Invoice 20251231 issued", "Version v10.2.1234 released", "Page 12 of 20", "Item 2025 Day Pack",
    "Zip-like amount 12345.67 shown", "Phone-like run 1234567890123 logged", "Run 41111111111111111111 logged",
    "Date 2025-12-31 and 12-31-2025", "Code 000-12-3456 rejected", "Code 666-12-3456 rejected",
    "Code 912-34-5678 rejected", "Office 12-3456789x", "Call 055-555-0123 rejected", "Call 212-155-0123 rejected",
    "Contact name@example", "Write to @example.test", "Statement for John Smith", "John Smith and Mary Jones",
    "Born in March", "12 items shipped", "Main Street closed", "page 3 of 5",
)

# Structurally valid look-alikes that no checksum or structure rule can reject. They are reported by design and
# counted by the false-match ceiling: a 9-digit string that passes the ABA check, an SSN-shaped part number, a
# phone-shaped part number, an EIN-shaped code.
HARD_LOOKALIKES = ("Total 123456780 due", "Part 555-01-2345", "Lot 212-555-0199 shipped", "Ratio 12-3456789 ok")
LOOKALIKE_LINES = LOOKALIKE_LINES + HARD_LOOKALIKES


def lookalike_pdf() -> bytes:
    pages = []
    for start in range(0, len(LOOKALIKE_LINES), 20):
        pg = Page()
        for i, line in enumerate(LOOKALIKE_LINES[start:start + 20]):
            pg.text(40, 60 + i * 18, 11, line)
        pages.append(pg)
    return build_pdf(pages)
