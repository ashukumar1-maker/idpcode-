"""Fixed fake PII values for the privacy canary. Every value is synthetic and unique enough that a leak is unambiguous.

Each type has three renderings: raw (as written in the document), compact (separators removed) and masked (last four
alphanumerics visible). The masked rendering comes from an independent function here, not from the production masker.
"""
from __future__ import annotations

from pdfgen import Page, build_pdf
from pii_fakes import TEMPLATES, TYPES, aba_complete, iban_complete, luhn_complete

FILE_NAME = "canary-statement-ZQ4471.pdf"


def _spaced(s: str, n: int = 4) -> str:
    return " ".join(s[i:i + n] for i in range(0, len(s), n))


_CARD = luhn_complete("411111265390022")
_IBAN = iban_complete("GB", "WEST61820473915208")

VALUES = {
    "account_number": "7391028465",
    "bank_loan_number": "LN58204917",
    "ssn_tax_id": "432-18-7654",
    "payment_card": _spaced(_CARD),
    "routing_number": aba_complete("27318406"),
    "iban": _spaced(_IBAN),
    "phone": "(317) 555-0148",
    "email": "zq.canary.4471@example.test",
    "date_of_birth": "07/19/1983",
    "drivers_license": "D5827193",
    "passport": "P52746381",
    "postal_code": "73914",
    "street_address": "4471 Cedar Street",
    "person_name": "Priya Raman",
}


def simple_mask(value: str) -> str:
    alnum = [i for i, c in enumerate(value) if c.isalnum()]
    keep = set(alnum[-4:]) if len(alnum) > 4 else set()
    return "".join(c if (not c.isalnum() or i in keep) else "*" for i, c in enumerate(value))


def compact(value: str) -> str:
    return "".join(c for c in value if c.isalnum() or c in "@._")


def renderings(types=None) -> list[str]:
    out = []
    for t in (types or TYPES):
        v = VALUES[t]
        out += [v, compact(v), simple_mask(v)]
    return list(dict.fromkeys(out))


def raw_renderings(types=None) -> list[str]:
    out = []
    for t in (types or TYPES):
        out += [VALUES[t], compact(VALUES[t])]
    return list(dict.fromkeys(out))


def leaks(haystack, needles) -> bool:
    """True when any rendering occurs in `haystack` (str or bytes), in UTF-8 or UTF-16 form."""
    if isinstance(haystack, str):
        haystack = haystack.encode("utf-8", "replace") + b"\x00" + haystack.encode("utf-16-le", "replace")
    for n in needles:
        if n.encode("utf-8") in haystack or n.encode("utf-16-le") in haystack:
            return True
    return False


def assert_no_leak(haystack, needles) -> None:
    """Fixed failure text: pytest must not print what leaked."""
    if leaks(haystack, needles):
        raise AssertionError("PII canary rendering found in a channel that must not carry it")


def canary_pdf() -> bytes:
    pg = Page(522, 1008)
    for i in range(4):
        pg.text(40, 40 + i * 14, 10, "Statement text line that fills the text layer for the page")
    for i, t in enumerate(TYPES):
        pg.text(72, 300 + i * 24, 12, TEMPLATES[t].format(v=VALUES[t]))
    return build_pdf([pg])
