"""The text-layer port shared by other_lines and PII, with the one usability gate and the pdfium implementation.

The engine assumes only four members: `usable`, `text`, `lines`, `polygon(start, end)`. A future OCR source needs a
second implementation of the same four members; select_text_layer() returning None is exactly "not available".
"""
from __future__ import annotations

import re
from typing import Protocol

import pypdfium2 as pdfium

from .config import Config
from .geometry import Frame, user_to_frame
from .pii import PiiLimitExceeded

_NEWLINE = re.compile(r"\r\n|\r|\n")
BLANK_HEIGHT_PT = 0.05      # a character box this flat is not ink (spaces, soft hyphens, UTF-16 low halves)
JUMP_HEIGHTS = 0.6          # boxes of one text line may differ vertically by at most this many character heights


class TextLayer(Protocol):
    @property
    def usable(self) -> bool: ...

    @property
    def text(self) -> str: ...

    @property
    def lines(self) -> list[tuple[int, int]]: ...

    def polygon(self, start: int, end: int) -> list[list[float]] | None: ...


def text_layer_usable(count: int, cfg: Config) -> bool:
    """The single gate. `count` is pdfium's character count: whitespace and the generated line separators are
    included (so 20 characters pass `text_layer_min_chars = 20` even when fewer are visible glyphs)."""
    return count >= cfg.text_layer_min_chars


class PdfiumTextLayer:
    """Page text read once; per-character boxes are fetched only for characters of a requested span."""

    usable = True

    def __init__(self, page: pdfium.PdfPage, frame: Frame, textpage, count: int, cfg: Config):
        self._page, self._frame, self._tp = page, frame, textpage
        self.text = textpage.get_text_range(0, count)
        self._units = None
        if self.text and max(self.text) > "\uffff":     # non-BMP characters take two pdfium (UTF-16) positions
            units, pos = [], 0
            for ch in self.text:
                units.append(pos)
                pos += 2 if ch > "\uffff" else 1
            self._units = units
        self.lines = [m for m in self._split()]

    def _split(self):
        start = 0
        for sep in _NEWLINE.finditer(self.text):
            if sep.start() > start:
                yield (start, sep.start())
            start = sep.end()
        if len(self.text) > start:
            yield (start, len(self.text))

    def _index(self, i: int) -> int:
        return i if self._units is None else self._units[i]

    def polygon(self, start: int, end: int):
        boxes = []
        for i in range(start, end):
            if self.text[i].isspace():
                continue
            b = self._tp.get_charbox(self._index(i))
            if b[3] - b[1] > BLANK_HEIGHT_PT:
                boxes.append(b)
        if not boxes:
            return None
        for a, b in zip(boxes, boxes[1:]):
            if abs(b[1] - a[1]) > JUMP_HEIGHTS * max(a[3] - a[1], b[3] - b[1]):
                return None
        l, b = min(x[0] for x in boxes), min(x[1] for x in boxes)
        r, t = max(x[2] for x in boxes), max(x[3] for x in boxes)
        return [list(user_to_frame(self._page, self._frame, x, y)) for x, y in ((l, t), (r, t), (r, b), (l, b))]


def select_text_layer(page: pdfium.PdfPage, frame: Frame, cfg: Config) -> PdfiumTextLayer | None:
    """None when the page has no usable text layer. Raises PiiLimitExceeded when it has more than
    `pii_max_page_chars` characters; the count is checked before the text is read."""
    tp = page.get_textpage()
    count = tp.count_chars()
    if not text_layer_usable(count, cfg):
        return None
    if count > cfg.pii_max_page_chars:
        raise PiiLimitExceeded()
    return PdfiumTextLayer(page, frame, tp, count, cfg)
