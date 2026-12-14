"""Synthetic PDFs for the 1.0 regression baseline. Fixed text and values, no randomness, nothing written to disk."""
from __future__ import annotations

import copy

from pdfgen import Page, barcode_matrix, build_pdf

_FILLER = "Statement text line that fills the text layer for the page"
_IGNORED = ("elapsed_s", "schema_version", "pii")   # the only keys 1.1 adds or changes when PII is off


def normalise(result: dict) -> dict:
    """Remove exactly the four keys the PII change may add or alter, at top level and per page."""
    out = copy.deepcopy(result)
    for k in _IGNORED:
        out.pop(k, None)
    for page in out.get("pages", []):
        for k in _IGNORED:
            page.pop(k, None)
    return out


def differences(a, b, path: str = "") -> list[str]:
    """Paths at which two normalised results differ (exact equality; floats compare exactly on the capture platform)."""
    a, b = (normalise(a), normalise(b)) if not path else (a, b)
    if isinstance(a, dict) and isinstance(b, dict):
        out = [f"{path}/{k}" for k in a.keys() ^ b.keys()]
        for k in a.keys() & b.keys():
            out += differences(a[k], b[k], f"{path}/{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path}[len]"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in differences(x, y, f"{path}[{i}]")]
    return [] if a == b and type(a) is type(b) else [path or "/"]


def _filler(pg: Page, n: int = 6) -> None:
    for i in range(n):
        pg.text(40, 60 + i * 14, 10, _FILLER)


def _barcode_page(fmt, text, x, y, w, h, mode="image", rotate=0) -> bytes:
    pg = Page(rotate=rotate)
    m = barcode_matrix(fmt, text)
    if mode == "image":
        pg.image(m, x, y, w, h)
    else:
        pg.vector(m, x, y, w, h, linear=fmt == "Code128")
    return build_pdf([pg])


def build_cases() -> dict[str, bytes]:
    other = Page()
    _filler(other)
    other.text(100, 700, 12, "0123456789 0123456789 0123", font="OCRB")
    plain = Page()
    for i in range(6):
        plain.text(40, 60 + i * 14, 10, "Total due 1234.56 on 12/31/2025 account ending 4321 thank you")
    mixed_text = Page()
    _filler(mixed_text)
    mixed_code = Page()
    mixed_code.image(barcode_matrix("QRCode", "MIXED-PAGE-2"), 100, 300, 90, 90)
    return {
        "qr_image": _barcode_page("QRCode", "https://example.test/a", 100, 300, 90, 90),
        "code128_vector": _barcode_page("Code128", "VECTOR-128", 100, 300, 220, 50, "vector"),
        "datamatrix_small": _barcode_page("DataMatrix", "DM-SMALL-1", 100, 300, 36, 36),
        "pdf417": _barcode_page("PDF417", "PDF417-TEST-0001", 100, 300, 200, 60),
        "qr_rotated_90": _barcode_page("QRCode", "ROTATED-90", 100, 300, 90, 90, rotate=90),
        "other_line_ocrb": build_pdf([other]),
        "plain_text_page": build_pdf([plain]),
        "blank_page": build_pdf([Page()]),
        "multi_page_mixed": build_pdf([mixed_text, mixed_code, Page()]),
    }
