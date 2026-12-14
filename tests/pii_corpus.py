"""Deterministic in-memory synthetic corpus for PII tests. Expected boxes come from tests/pii_metrics.py (Helvetica
metrics and the DR-004 convention), never from detector output. Nothing is written to disk."""
from __future__ import annotations

from dataclasses import dataclass, field

from pdfgen import Page, barcode_matrix, build_pdf
from pii_fakes import TEMPLATES, TYPES, make_fakes
from pii_metrics import expected_box, frame_box

PAGE_W, PAGE_H = 522, 1008
SIZE = 12
LINE_X = 72
FILLER = "Statement text line that fills the text layer for the page"


@dataclass(frozen=True)
class Expected:
    page: int
    pii_type: str
    box: tuple = field(compare=True)               # (x, y, w, h) in the visible frame
    value: str = field(repr=False, default="")


@dataclass(frozen=True)
class Doc:
    name: str
    pdf: bytes = field(repr=False)
    expected: tuple = ()
    statuses: tuple = ()                           # expected pii.status per page when every type is requested


def _filler(pg: Page, n: int = 4) -> None:
    for i in range(n):
        pg.text(40, 40 + i * 14, 10, FILLER)


def _line(pg: Page, y: float, text: str, hidden: bool = False) -> None:
    (pg.hidden_text if hidden else pg.text)(LINE_X, y, SIZE, text)


def _expect(page_no, pii_type, y, template, value, rotate=0, crop=None, w=PAGE_W, h=PAGE_H) -> Expected:
    line = template.format(v=value)
    start = template.index("{v}")
    box = expected_box(LINE_X, y, SIZE, line, start, start + len(value))
    return Expected(page_no, pii_type, tuple(round(c, 3) for c in frame_box(box, w, h, rotate, crop)), value)


def _types_page(fakes, types, rotate=0, crop=None, first_y=300.0, step=24.0, hidden=False, page_no=1):
    pg = Page(PAGE_W, PAGE_H, rotate=rotate, crop=crop)
    _filler(pg)
    expected = []
    for i, t in enumerate(types):
        y = first_y + i * step
        _line(pg, y, TEMPLATES[t].format(v=fakes[t]), hidden)
        expected.append(_expect(page_no, t, y, TEMPLATES[t], fakes[t], rotate, crop))
    return pg, expected


def _scanned_page() -> Page:
    pg = Page()
    pg.image(barcode_matrix("QRCode", "SCANNED-PAGE"), 100, 300, 90, 90)
    return pg


def build_corpus(seed: int = 0) -> dict[str, Doc]:
    fakes = make_fakes(seed)
    docs: dict[str, Doc] = {}
    for t in TYPES:
        pg, exp = _types_page(fakes, [t])
        docs[f"type_{t}"] = Doc(f"type_{t}", build_pdf([pg]), tuple(exp), ("checked",))
    pg, exp = _types_page(fakes, TYPES)
    docs["all_types"] = Doc("all_types", build_pdf([pg]), tuple(exp), ("checked",))
    for rot in (90, 180, 270):
        pg, exp = _types_page(fakes, TYPES, rotate=rot)
        docs[f"rotated_{rot}"] = Doc(f"rotated_{rot}", build_pdf([pg]), tuple(exp), ("checked",))
    crop = (36, 40, 450, 620)
    pg, exp = _types_page(fakes, TYPES, crop=crop)
    docs["cropped"] = Doc("cropped", build_pdf([pg]), tuple(exp), ("checked",))
    docs["image_only"] = Doc("image_only", build_pdf([_scanned_page()]), (), ("not_available",))

    p1, e1 = _types_page(fakes, ["account_number", "email"], page_no=1)
    p3, e3 = _types_page(fakes, ["phone", "ssn_tax_id"], page_no=3)
    docs["multi_page"] = Doc("multi_page", build_pdf([p1, _scanned_page(), p3]), tuple(e1 + e3),
                             ("checked", "not_available", "checked"))

    pg = Page(PAGE_W, PAGE_H)
    _filler(pg)
    masked = {"account_number": "XXXX6789", "ssn_tax_id": "XXX-XX-6789"}
    exp = []
    for i, t in enumerate(masked):
        y = 300 + i * 24
        _line(pg, y, TEMPLATES[t].format(v=masked[t]))
        exp.append(_expect(1, t, y, TEMPLATES[t], masked[t]))
    docs["premasked"] = Doc("premasked", build_pdf([pg]), tuple(exp), ("checked",))

    pg, exp = _types_page(fakes, ["account_number"], hidden=True)
    docs["hidden_text"] = Doc("hidden_text", build_pdf([pg]), tuple(exp), ("checked",))

    low = Page(PAGE_W, PAGE_H)
    low.text(LINE_X, 300, SIZE, "Acct 123456 ok")          # 14 characters: below the gate
    docs["low_text"] = Doc("low_text", build_pdf([low]), (), ("not_available",))
    docs["blank"] = Doc("blank", build_pdf([Page(PAGE_W, PAGE_H)]), (), ("not_available",))
    return docs


def dense_page_pdf(count: int) -> bytes:
    """One tall page with `count` email matches, one per line (test-only builder for the match-cap boundary)."""
    pg = Page(PAGE_W, max(1008, int(160 + 6.5 * count)))
    _filler(pg)
    for i in range(count):
        pg.text(40, 120 + i * 6.5, 5, f"u{i:04d}@example.test")
    return build_pdf([pg])
