# M3 — Fusion, Other-type lines and the `detect` pipeline

**Part of:** `docs/plan/plan-index.md`. **Depends on:** M2. **Blocks:** M4, M5, M6.

**Goal.** Add the only merging stage (`fusion`), the Other-type line port and its text-layer adapter, assemble a page (`process_page`), and expose `core.detect` with per-page status. After this milestone the detector works end to end in-process on synthetic PDFs. Subprocess isolation, deadlines and serialisation come later (M5, M4).

**Exit criteria.** One code is reported once however many passes found it; distinct adjacent codes stay separate; an undecodable damaged code is returned with `decoded=false`; MICR-font lines are reported as `other` on born-digital pages and scanned pages report `not_available`; `detect` is deterministic and echoes the config hash; the import-boundary test exists and passes.

**Execution notes.** Confidence is a provisional relative score (OQ-8); the formula below is a starting point, not a calibrated probability. The font-name call follows DR-009; adjust `core/other_lines/text_layer.py::_font_name` only.

---

### M3-T01 Fusion merges the same code

**Required skills/MCPs:** provana-tdd; [PII] (text compared as `Sensitive`, never unwrapped).
**Files:** Create `src/barcode_detector/core/fusion.py`, `tests/test_fusion_merge.py`, `tests/support/candidates.py`. (The first implementation is deliberately minimal; T02, T03 and T05 each tighten one rule after a failing test.)
**AC:** Candidates with IoU >= `fusion_iou_threshold` and equal text become one `FusedCode` with the support count; identical text far apart stays two codes. **Covers:** FR-4, AD-4.

- Step 1 `tests/support/candidates.py`:
```python
from barcode_detector.core.geometry import Px
from barcode_detector.core.models import Symbology
from barcode_detector.core.passes.types import RawCandidate
from barcode_detector.core.sensitive import Sensitive


def cand(bbox, text=b"A", prov="p1", sym=Symbology.QR, quality=1.0):
    x0, y0, x1, y1 = bbox
    return RawCandidate(sym, (Px(x0, y0), Px(x1, y0), Px(x1, y1), Px(x0, y1)),
                        None if text is None else Sensitive(text), prov, quality)
```
`tests/test_fusion_merge.py`:
```python
import pytest
from barcode_detector.core.fusion import fuse
from support.candidates import cand

pytestmark = pytest.mark.req("FR-4", "AD-4")

def test_same_text_and_overlap_merge_with_support(fast_settings):
    out = fuse([cand((0, 0, 100, 100), prov="p1"), cand((10, 0, 110, 100), prov="p2:t1:s1.0"), cand((0, 10, 100, 110), prov="p2:inv")],
               fast_settings)
    assert len(out) == 1 and out[0].support == 3

def test_identical_text_far_apart_is_two_codes(fast_settings):
    assert len(fuse([cand((0, 0, 50, 50)), cand((500, 500, 550, 550))], fast_settings)) == 2
```
- Step 2 (RED): `python -m pytest tests/test_fusion_merge.py -q` -> `ModuleNotFoundError: ...fusion`.
- Step 3 `core/fusion.py`:
```python
"""The only stage that merges, drops or scores (AD-4)."""
from dataclasses import dataclass

from barcode_detector.core.geometry import bbox_of, iou_bbox
from barcode_detector.core.models import Symbology
from barcode_detector.core.sensitive import Sensitive

_PASS_RANK = {"p1": 0, "p2": 1, "p3": 2}


@dataclass(frozen=True)
class FusedCode:
    symbology: Symbology
    polygon_px: tuple
    text: Sensitive | None
    confidence: float
    support: int


def _bbox(c):
    return bbox_of(c.polygon_px)


def _rank(c) -> int:
    return _PASS_RANK[c.provenance.split(":")[0]]


def _order_key(c):
    b = _bbox(c)
    return (b[1], b[0])


def _best_key(c):
    b = _bbox(c)
    return (_rank(c), -(b[2] - b[0]) * (b[3] - b[1]))


def _compatible(a, b) -> bool:
    return a.text == b.text


def fuse(candidates, settings) -> list:
    clusters: list = []
    for c in sorted(candidates, key=_order_key):
        for cl in clusters:
            rep = min(cl, key=_best_key)
            if iou_bbox(_bbox(rep), _bbox(c)) >= settings.fusion_iou_threshold and _compatible(rep, c):
                cl.append(c)
                break
        else:
            clusters.append([c])
    fused = []
    for cl in clusters:
        rep = min(cl, key=_best_key)
        fused.append(FusedCode(rep.symbology, rep.polygon_px, rep.text, 0.0, len(cl)))
    return sorted(fused, key=lambda f: (bbox_of(f.polygon_px)[1], bbox_of(f.polygon_px)[0], f.symbology.value, f.text is None))
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): fusion merge`).

### M3-T02 A decoded candidate beats an undecoded one

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `tests/test_fusion_merge.py` (new tests), `src/barcode_detector/core/fusion.py` if needed.
**AC:** A decoded and an undecoded candidate that overlap above the threshold become one decoded code using the decoded candidate's polygon; two overlapping undecoded candidates become one. **Covers:** FR-4, FR-5, AD-4.

- Step 1 add to `tests/test_fusion_merge.py`:
```python
from barcode_detector.core.models import Symbology

def test_decoded_wins_over_undecoded(fast_settings):
    out = fuse([cand((0, 0, 100, 100), text=None, prov="p3", sym=Symbology.UNKNOWN), cand((5, 5, 105, 105), text=b"A", prov="p2:t0:s2.0")],
               fast_settings)
    assert len(out) == 1 and out[0].text is not None and out[0].symbology is Symbology.QR
    assert out[0].polygon_px[0].x == 5

def test_two_undecoded_merge_into_one(fast_settings):
    out = fuse([cand((0, 0, 50, 50), text=None, prov="p3", sym=Symbology.UNKNOWN), cand((2, 2, 52, 52), text=None, prov="p3", sym=Symbology.UNKNOWN)],
               fast_settings)
    assert len(out) == 1 and out[0].text is None
```
- Step 2 (RED): `python -m pytest tests/test_fusion_merge.py -q` -> `test_decoded_wins_over_undecoded` fails with `assert 2 == 1` (decoded and undecoded texts are not equal in the T01 rule).
- Step 3 edit `fusion.py`: `_compatible(a, b)` returns `a.text is None or b.text is None or a.text == b.text`; `_best_key` becomes `(0 if c.decoded else 1, _rank(c), -(area))` so a decoded candidate is always the representative.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test(core): fusion decoded-over-undecoded`).

### M3-T03 Distinct adjacent codes are never merged

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `tests/test_fusion_merge.py`.
**AC:** Two decoded candidates with different text stay separate even at IoU 0.9; they do not absorb a later undecoded candidate twice. **Covers:** FR-4, AD-4.

- Step 1 add:
```python
from barcode_detector.core.sensitive import Sensitive

def test_different_decoded_text_is_never_merged(fast_settings):
    out = fuse([cand((0, 0, 100, 100), text=b"A"), cand((2, 2, 102, 102), text=b"B")], fast_settings)
    assert len(out) == 2

def test_undecoded_joins_the_best_overlapping_code(fast_settings):
    # A and B are distinct codes (IoU 0.33); the undecoded region overlaps both above the threshold but B more (0.65 vs 0.52)
    out = fuse([cand((0, 0, 100, 100), text=b"A"), cand((50, 0, 150, 100), text=b"B"),
                cand((30, 2, 130, 102), text=None, prov="p3", sym=Symbology.UNKNOWN)], fast_settings)
    assert len(out) == 2
    assert [f.support for f in out if f.text == Sensitive(b"B")] == [2]
    assert [f.support for f in out if f.text == Sensitive(b"A")] == [1]
```
- Step 2 (RED): `python -m pytest tests/test_fusion_merge.py -q` -> `test_undecoded_joins_the_best_overlapping_code` fails (the first compatible cluster, A, wins). The first test passes at once (T02's rule already forbids merging different texts) and stays as a regression.
- Step 3 edit `fuse`: choose the compatible cluster with the highest IoU instead of the first:
```python
    for c in sorted(candidates, key=_order_key):
        best, best_iou = None, 0.0
        for cl in clusters:
            rep = min(cl, key=_best_key)
            v = iou_bbox(_bbox(rep), _bbox(c))
            if v >= settings.fusion_iou_threshold and _compatible(rep, c) and v > best_iou:
                best, best_iou = cl, v
        if best is None:
            clusters.append([c])
        else:
            best.append(c)
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test(core): fusion keeps distinct codes`).

### M3-T04 Confidence in [0, 1] from fusion only

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/fusion.py`; Create `tests/test_fusion_confidence.py`.
**AC:** Every `FusedCode.confidence` lies in [0, 1]; decoded codes score above undecoded ones; more supporting passes never lower the score. **Covers:** AD-4, OQ-8 (provisional).

- Step 1 `tests/test_fusion_confidence.py`:
```python
import pytest
from barcode_detector.core.fusion import fuse
from barcode_detector.core.models import Symbology
from support.candidates import cand

pytestmark = pytest.mark.req("AD-4", "OQ-8")

def _conf(cands, s):
    (f,) = fuse(cands, s)
    return f.confidence

def test_range_and_ordering(fast_settings):
    one = _conf([cand((0, 0, 100, 100))], fast_settings)
    three = _conf([cand((0, 0, 100, 100)), cand((1, 0, 101, 100), prov="p2:inv"), cand((0, 1, 100, 101), prov="p2:t0:s1.0")], fast_settings)
    undec = _conf([cand((0, 0, 100, 100), text=None, prov="p3", sym=Symbology.UNKNOWN, quality=0.8)], fast_settings)
    assert all(0.0 <= v <= 1.0 for v in (one, three, undec))
    assert three >= one > undec

def test_quality_raises_undecoded_confidence(fast_settings):
    low = _conf([cand((0, 0, 100, 100), text=None, prov="p3", sym=Symbology.UNKNOWN, quality=0.1)], fast_settings)
    high = _conf([cand((0, 0, 100, 100), text=None, prov="p3", sym=Symbology.UNKNOWN, quality=0.9)], fast_settings)
    assert high > low
```
- Step 2 (RED): `python -m pytest tests/test_fusion_confidence.py -q` -> `ValueError: not enough values to unpack`/assertion: confidence is 0.0 for all.
- Step 3 edit `fuse` (rep selection loop) to compute:
```python
def _confidence(rep, support: int) -> float:
    q = max(0.0, min(1.0, rep.quality))
    v = 0.6 + 0.3 * min(support, 3) / 3 + 0.1 * q if rep.decoded else 0.1 + 0.4 * q
    return round(max(0.0, min(1.0, v)), 4)
```
and construct `FusedCode(..., _confidence(rep, len(cl)), len(cl))` with `quality=max(c.quality for c in cl)` applied to the representative (use `dataclasses.replace(rep, quality=...)` before scoring).
- Step 4 (GREEN): passes; earlier fusion tests stay green.
- Step 5: checkpoint (`feat(core): fusion confidence`).

### M3-T05 Fusion is order-independent

**Required skills/MCPs:** provana-tdd.
**Files:** Create `tests/test_fusion_order.py`.
**AC:** Every permutation of a mixed candidate set produces an identical fused list. **Covers:** AD-6, AD-4, FR-15 (determinism).

- Step 1 `tests/test_fusion_order.py`:
```python
import itertools
import pytest
from barcode_detector.core.fusion import fuse
from barcode_detector.core.models import Symbology
from support.candidates import cand

pytestmark = pytest.mark.req("AD-6", "AD-4")

def test_all_permutations_give_the_same_result(fast_settings):
    cs = [cand((0, 0, 100, 100), b"A", "p1"), cand((3, 3, 103, 103), b"A", "p2:t1:s1.0"),
          cand((0, 0, 100, 100), None, "p3", Symbology.UNKNOWN, 0.5), cand((300, 0, 380, 80), b"B", "p1")]
    ref = fuse(cs, fast_settings)
    assert all(fuse(list(p), fast_settings) == ref for p in itertools.permutations(cs))
```
- Step 2 (RED): `python -m pytest tests/test_fusion_order.py -q` -> an assertion failure: the decoded and undecoded candidates tie on `(y0, x0)` in the T01 key, so input order leaks into the result.
- Step 3 edit `fusion.py`: make the key total:
```python
def _order_key(c):
    b = _bbox(c)
    return (b[1], b[0], c.symbology.value, not c.decoded, _rank(c), b[3], b[2], c.provenance)
```
and make the final sort key `(bbox y0, bbox x0, symbology value, text is None, support)`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test(core): fusion order independence`).

### M3-T06 `LineSource` port and coordinate kinds

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/geometry.py`; Create `src/barcode_detector/core/other_lines/__init__.py` (empty), `src/barcode_detector/core/other_lines/port.py`, `tests/test_line_port.py`.
**AC:** `Coord` names the three coordinate kinds and `to_pt` converts a point of any kind to Page Points; a `LineSource` declares its coordinate kind. **Covers:** AD-2, AD-5.

- Step 1 `tests/test_line_port.py`:
```python
import pytest
from barcode_detector.core.geometry import Coord, PageFrame, PdfUser, Pt, Px, to_pt
from barcode_detector.core.other_lines.port import LineHit, LineSource

pytestmark = pytest.mark.req("AD-2", "AD-5")
F = PageFrame.from_box((10, 20, 210, 120), 90)       # 100 x 200 visible frame

def test_to_pt_dispatches_on_kind():
    assert to_pt(F, (200, 400), Coord.PT, Pt(1, 2)) == Pt(1, 2)
    assert to_pt(F, (200, 400), Coord.PX, Px(200, 400)) == Pt(100, 200)
    assert to_pt(F, (200, 400), Coord.PDF_USER, PdfUser(10, 20)) == Pt(0, 0)

def test_a_source_declares_its_kind():
    class Fake:
        coord_type = Coord.PDF_USER
        def available(self, page): return True
        def lines(self, page, frame): return [LineHit((PdfUser(0, 0),) * 4)]
    src: LineSource = Fake()
    assert src.coord_type is Coord.PDF_USER and len(src.lines(None, F)[0].polygon) == 4
```
- Step 2 (RED): `python -m pytest tests/test_line_port.py -q` -> `ImportError: cannot import name 'Coord'`.
- Step 3 append to `geometry.py` (add `from enum import Enum`):
```python
class Coord(str, Enum):
    PX = "px"
    PDF_USER = "pdf_user"
    PT = "pt"


def to_pt(frame: PageFrame, raster_size: tuple, kind: Coord, p) -> Pt:
    if kind is Coord.PX:
        return px_to_pt(frame, raster_size, p)
    if kind is Coord.PDF_USER:
        return pdfuser_to_pt(frame, p)
    return p
```
`core/other_lines/port.py`:
```python
from dataclasses import dataclass
from typing import Protocol

from barcode_detector.core.geometry import Coord, PageFrame


@dataclass(frozen=True)
class LineHit:
    polygon: tuple              # 4 points in the source's declared coordinate kind


class LineSource(Protocol):
    coord_type: Coord

    def available(self, page) -> bool: ...

    def lines(self, page, frame: PageFrame) -> list: ...
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): line source port`).

### M3-T07 Text layer: characters grouped into upright lines on rotated pages

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/core/other_lines/text_layer.py`; Modify `src/barcode_detector/core/settings.py`; Create `tests/test_text_layer_lines.py`.
**AC:** `read_chars` + `group_lines` produce one line per printed line, upright in the visible frame, on `/Rotate` 0, 90 and 270 pages; each line carries its PDF-user-space union box. **Covers:** FR-7, AD-5, AD-2.

- Step 1 `tests/test_text_layer_lines.py`:
```python
import pytest
from barcode_detector.core.render import open_document, page_frame
from barcode_detector.core.other_lines.text_layer import group_lines, line_text, read_chars
from support.pdfgen import PdfBuilder

pytestmark = pytest.mark.req("FR-7", "AD-5", "AD-2")

@pytest.mark.parametrize("rot", [0, 90, 270])
def test_two_printed_lines_become_two_lines(rot, fast_settings):
    b = PdfBuilder(); p = b.add_page(width=240, height=240, rotate=rot)
    p.add_text("0123456789012", 30, 100, size=12, font="MICRTest")
    p.add_text("hello world", 30, 140, size=10)
    with open_document(b.build()) as doc:
        frame = page_frame(doc[0])
        lines = group_lines(read_chars(doc[0], frame), fast_settings.line_max_gap_em)
    assert [line_text(l) for l in lines] == ["0123456789012", "hello world"]
    micr = lines[0]
    assert all(c.font for c in micr) and any("MICR" in c.font.upper() for c in micr)
```
- Step 2 (RED): `python -m pytest tests/test_text_layer_lines.py -q` -> `ModuleNotFoundError: ...text_layer`.
- Step 3 `core/other_lines/text_layer.py`:
```python
import ctypes
from dataclasses import dataclass

import pypdfium2.raw as pdfium_raw

from barcode_detector.core.geometry import PdfUser, pdfuser_to_pt


@dataclass(frozen=True)
class Char:
    ch: str
    user: tuple        # (l, b, r, t) in PDF user space
    frame: tuple       # (x0, y0, x1, y1) in Page Points, top-left origin
    font: str


def _font_name(textpage, i: int) -> str:
    buf = ctypes.create_string_buffer(128)
    flags = ctypes.c_int(0)
    pdfium_raw.FPDFText_GetFontInfo(textpage.raw, i, buf, 128, ctypes.byref(flags))      # call shape per DR-009
    return buf.value.decode("latin-1")


def read_chars(page, frame) -> list:
    tp = page.get_textpage()
    try:
        out = []
        for i in range(tp.count_chars()):
            code = pdfium_raw.FPDFText_GetUnicode(tp.raw, i)
            l, b, r, t = tp.get_charbox(i)
            a, c = pdfuser_to_pt(frame, PdfUser(l, b)), pdfuser_to_pt(frame, PdfUser(r, t))
            out.append(Char(chr(code) if code else " ", (l, b, r, t),
                            (min(a.x, c.x), min(a.y, c.y), max(a.x, c.x), max(a.y, c.y)), _font_name(tp, i)))
        return out
    finally:
        tp.close()


def group_lines(chars, max_gap_em: float) -> list:
    lines, cur = [], []

    def flush():
        while cur and cur[0].ch.isspace():
            cur.pop(0)
        while cur and cur[-1].ch.isspace():
            cur.pop()
        if cur:
            lines.append(list(cur))
        cur.clear()

    for c in chars:
        if c.ch in ("\r", "\n"):
            flush()
            continue
        if cur:
            p = cur[-1]
            h = max(p.frame[3] - p.frame[1], 1e-6)
            dy = abs((c.frame[1] + c.frame[3]) / 2 - (p.frame[1] + p.frame[3]) / 2)
            if dy > 0.5 * h or c.frame[0] - p.frame[2] > max_gap_em * h or c.frame[2] < p.frame[0]:
                flush()
        cur.append(c)
    flush()
    return lines


def line_text(line) -> str:
    return "".join(c.ch for c in line)
```
add to `Settings`: `line_max_gap_em: float = 3.0`.
- Step 4 (GREEN): passes. If pdfium inserts generated space/newline characters the test shows it: adjust only the grouping, not the expectation.
- Step 5: checkpoint (`feat(core): text-layer character reading and line grouping`).

### M3-T08 Other-line rules: font name, shape and edge-mark exclusion

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/other_lines/text_layer.py`, `src/barcode_detector/core/settings.py`; Create `tests/test_other_line_rules.py`.
**AC:** `is_other_line` accepts a MICR-named numeric line and rejects: a normal-font numeric line, a MICR-font line shorter than `other_min_chars`, a MICR line with too few digits, and a MICR line that is an edge mark. **Covers:** FR-7, AD-5, OQ-6.

- Step 1 `tests/test_other_line_rules.py`:
```python
import pytest
from barcode_detector.core.geometry import PageFrame
from barcode_detector.core.other_lines.text_layer import Char, is_other_line
from barcode_detector.core.settings import Settings

pytestmark = pytest.mark.req("FR-7", "AD-5", "OQ-6")
F, S = PageFrame.from_box((0, 0, 522, 1008), 0), Settings()

def line(text, font, x=100.0, y=500.0, size=12.0):
    w = size * 0.6
    return [Char(c, (x + i * w, 0, x + (i + 1) * w, size), (x + i * w, y, x + (i + 1) * w, y + size), font) for i, c in enumerate(text)]

@pytest.mark.parametrize("text,font,x,y,size,expected", [
    ("0123456789012", "MICRTest", 100, 500, 12, True),
    ("0123456789012", "ABCDEF+E13B-Regular", 100, 500, 12, True),
    ("0123456789012", "Helvetica", 100, 500, 12, False),            # numeric but not an OCR/MICR font
    ("0123456", "MICRTest", 100, 500, 12, False),                    # below other_min_chars (8)
    ("ABCDEFGHIJKL", "MICRTest", 100, 500, 12, False),               # no digits
    ("01234567", "MICRTest", 2, 500, 2.5, False),                    # thin mark at the page edge
])
def test_rules(text, font, x, y, size, expected):
    assert is_other_line(line(text, font, x, y, size), F, S) is expected
```
- Step 2 (RED): `python -m pytest tests/test_other_line_rules.py -q` -> `ImportError: cannot import name 'is_other_line'`.
- Step 3 add to `Settings`: `other_font_patterns: str = "micr,e-?13b,ocr-?[ab]"`, `other_min_chars: int = 8`, `other_min_digit_ratio: float = 0.5`, `other_min_aspect: float = 3.0`. Append to `text_layer.py` (add `import re`, `from barcode_detector.core.rules import is_edge_mark`):
```python
def is_other_line(line, frame, s) -> bool:
    text = line_text(line).strip()
    compact = "".join(text.split())
    if len(compact) < s.other_min_chars:
        return False
    if not any(re.search(p.strip(), c.font, re.I) for p in s.other_font_patterns.split(",") if p.strip() for c in line):
        return False
    if sum(ch.isdigit() for ch in compact) / len(compact) < s.other_min_digit_ratio:
        return False
    x0, y0 = min(c.frame[0] for c in line), min(c.frame[1] for c in line)
    x1, y1 = max(c.frame[2] for c in line), max(c.frame[3] for c in line)
    w, h = x1 - x0, max(y1 - y0, 1e-6)
    return w / h >= s.other_min_aspect and not is_edge_mark((x0, y0, x1, y1), frame, s)
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): other-line rules`).

### M3-T09 Text-layer availability and the `other_lines` flag

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/other_lines/text_layer.py`; Create `src/barcode_detector/core/other_lines/service.py`, `tests/test_other_lines_flag.py`.
**AC:** `TextLayerSource.available` is false for an image-only page and true from `text_layer_min_chars` non-space characters; `check_other_lines` returns `not_available` with no hits for a scanned page and `checked` with the MICR line for a born-digital page. **Covers:** FR-7, AD-5 (F-16).

- Step 1 `tests/test_other_lines_flag.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.models import OtherLines
from barcode_detector.core.other_lines.service import check_other_lines
from barcode_detector.core.other_lines.text_layer import TextLayerSource
from barcode_detector.core.render import open_document, page_frame
from support.pdfgen import PdfBuilder, scanned_page

pytestmark = pytest.mark.req("FR-7", "AD-5")

def _checked(pdf, settings):
    with open_document(pdf) as doc:
        return check_other_lines(TextLayerSource(settings), doc[0], page_frame(doc[0]))

def test_scanned_page_is_not_available(fast_settings):
    b = PdfBuilder(); scanned_page(b, [("qr", "SCAN-1", (40, 40, 120, 120))])
    flag, hits = _checked(b.build(), fast_settings)
    assert flag is OtherLines.NOT_AVAILABLE and hits == []

def test_born_digital_page_reports_the_micr_line(fast_settings):
    b = PdfBuilder(); p = b.add_page(width=240, height=240)
    p.add_text("0123456789012", 30, 100, size=12, font="MICRTest")
    p.add_text("Some ordinary statement text lives on this page for the length test.", 30, 140, size=8)
    flag, hits = _checked(b.build(), fast_settings)
    assert flag is OtherLines.CHECKED and len(hits) == 1 and len(hits[0].polygon) == 4

def test_threshold_boundary_counts_non_space_characters(fast_settings):
    s = dataclasses.replace(fast_settings, text_layer_min_chars=10)
    for text, expect in (("abcd efgh i", False), ("abcd efgh ij", True)):      # 9 vs 10 non-space characters
        b = PdfBuilder(); b.add_page(width=240, height=240).add_text(text, 30, 100, size=10)
        with open_document(b.build()) as doc:
            assert TextLayerSource(s).available(doc[0]) is expect
```
- Step 2 (RED): `python -m pytest tests/test_other_lines_flag.py -q` -> `ModuleNotFoundError: ...service`.
- Step 3 append to `text_layer.py`:
```python
class TextLayerSource:
    coord_type = Coord.PDF_USER

    def __init__(self, settings):
        self.s = settings

    def available(self, page) -> bool:
        tp = page.get_textpage()
        try:
            return len("".join(tp.get_text_range().split())) >= self.s.text_layer_min_chars
        finally:
            tp.close()

    def lines(self, page, frame) -> list:
        hits = []
        for line in group_lines(read_chars(page, frame), self.s.line_max_gap_em):
            if is_other_line(line, frame, self.s):
                l, b = min(c.user[0] for c in line), min(c.user[1] for c in line)
                r, t = max(c.user[2] for c in line), max(c.user[3] for c in line)
                hits.append(LineHit((PdfUser(l, b), PdfUser(r, b), PdfUser(r, t), PdfUser(l, t))))
        return hits
```
(imports `Coord` from geometry and `LineHit` from `port`). `core/other_lines/service.py`:
```python
from barcode_detector.core.models import OtherLines


def check_other_lines(source, page, frame):
    """(flag, hits). A page without a usable text layer is `not_available`, never a silent empty list (AD-5)."""
    if not source.available(page):
        return OtherLines.NOT_AVAILABLE, []
    return OtherLines.CHECKED, source.lines(page, frame)
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): text-layer source and other_lines flag`).

### M3-T10 `process_page`: render, pass 1, fusion, lines, geometry in Page Points

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `src/barcode_detector/core/page_pipeline.py`, `tests/test_page_pipeline.py`.
**AC:** For a page with one QR and one MICR-font line, `process_page` returns an `ok` `PageResult` whose barcode detection has `type_value == "qr"`, decoded text, polygon and bbox in Page Points (bbox IoU >= 0.85 with the placement), matching pixel values at the Render DPI, and whose line is type `other`, undecoded, with symbology `None`; filtering `type_value != "other"` leaves only the barcode. **Covers:** FR-2, FR-3, FR-7, AD-2, AD-5.

- Step 1 `tests/test_page_pipeline.py`:
```python
import pytest
from barcode_detector.core.geometry import iou_bbox
from barcode_detector.core.models import OtherLines, PageStatus
from barcode_detector.core.page_pipeline import process_page
from barcode_detector.core.render import open_document
from barcode_detector.core.sensitive import Sensitive
from support.pdfgen import PdfBuilder, draw_code

pytestmark = pytest.mark.req("FR-2", "FR-3", "FR-7", "AD-2", "AD-5")
QR = (30.0, 30.0, 110.0, 110.0)

def _pdf(rot=0):
    b = PdfBuilder(); p = b.add_page(width=240, height=240, rotate=rot)
    draw_code(p, "qr", "PAGE-1", QR)
    p.add_text("0123456789012", 30, 160, size=12, font="MICRTest")
    p.add_text("Some ordinary statement text lives on this page for the length test.", 30, 200, size=8)
    return b.build()

@pytest.mark.parametrize("rot", [0, 90])
def test_barcode_and_other_line(rot, fast_settings):
    with open_document(_pdf(rot)) as doc:
        res = process_page(doc, 0, fast_settings)
    assert res.status is PageStatus.OK and res.page == 1 and res.other_lines is OtherLines.CHECKED
    assert res.width_pt == pytest.approx(240) and res.width_px == pytest.approx(240 * fast_settings.render_dpi / 72, abs=1)
    codes = [d for d in res.detections if d.type_value != "other"]
    lines = [d for d in res.detections if d.type_value == "other"]
    assert len(codes) == 1 and len(lines) == 1
    q = codes[0]
    assert q.type_value == "qr" and q.text == Sensitive(b"PAGE-1") and q.decoded and 0 <= q.confidence <= 1
    assert iou_bbox(q.bbox_pt, QR) >= 0.85
    k = fast_settings.render_dpi / 72
    assert q.bbox_px == pytest.approx(tuple(v * k for v in q.bbox_pt), abs=1.0)
    o = lines[0]
    assert o.symbology is None and not o.decoded and o.text is None and len(o.polygon_pt) == 4
```
- Step 2 (RED): `python -m pytest tests/test_page_pipeline.py -q` -> `ModuleNotFoundError: ...page_pipeline`.
- Step 3 `core/page_pipeline.py`:
```python
from dataclasses import dataclass

from barcode_detector.core.fusion import fuse
from barcode_detector.core.geometry import (Pt, Px, bbox_of, clamp_polygon, order_polygon, pt_to_px, px_to_pt,
                                            round_pt, to_pt)
from barcode_detector.core.models import Detection, PageResult, PageStatus
from barcode_detector.core.other_lines.service import check_other_lines
from barcode_detector.core.other_lines.text_layer import TextLayerSource
from barcode_detector.core.passes import pass1
from barcode_detector.core.render import page_frame, render_page


@dataclass(frozen=True)
class Geometry:
    polygon_pt: tuple
    bbox_pt: tuple
    polygon_px: tuple
    bbox_px: tuple
    clamped: bool


def build_geometry(raster, polygon_pt_raw) -> Geometry:
    c = clamp_polygon(raster.frame, polygon_pt_raw)
    poly = order_polygon(tuple(Pt(round_pt(p.x), round_pt(p.y)) for p in c.polygon))
    px = tuple(Px(round_pt(q.x), round_pt(q.y)) for q in (pt_to_px(raster.frame, raster.size, p) for p in poly))
    return Geometry(poly, bbox_of(poly), px, bbox_of(px), c.moved)


def _barcode(raster, f) -> tuple:
    g = build_geometry(raster, tuple(px_to_pt(raster.frame, raster.size, p) for p in f.polygon_px))
    return Detection(f.symbology, g.polygon_pt, g.bbox_pt, g.polygon_px, g.bbox_px, f.text is not None, f.confidence, f.text), g


def _other(raster, source, hit) -> tuple:
    g = build_geometry(raster, tuple(to_pt(raster.frame, raster.size, source.coord_type, p) for p in hit.polygon))
    return Detection(None, g.polygon_pt, g.bbox_pt, g.polygon_px, g.bbox_px, False, 1.0, None), g


def process_page(doc, index: int, settings, source=None) -> PageResult:
    page = doc[index]
    try:
        frame = page_frame(page)
        raster = render_page(page, frame, settings.render_dpi, settings.limits)
        source = source or TextLayerSource(settings)
        built = [_barcode(raster, f) for f in fuse(list(pass1.run(raster, settings).candidates), settings)]
        flag, hits = check_other_lines(source, page, frame)
        built += [_other(raster, source, h) for h in hits]
        dets = sorted((d for d, _ in built), key=lambda d: (d.bbox_pt[1], d.bbox_pt[0], d.type_value, d.decoded))
        w_px, h_px = raster.size
        return PageResult(page=index + 1, status=PageStatus.OK, width_pt=round_pt(frame.width_pt), height_pt=round_pt(frame.height_pt),
                          width_px=w_px, height_px=h_px, other_lines=flag, detections=tuple(dets))
    finally:
        page.close()
```
- Step 4 (GREEN): passes for both rotations.
- Step 5: checkpoint (`feat(core): process_page`).

### M3-T11 Clamps are counted, never silent

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/page_pipeline.py`, `tests/test_page_pipeline.py`; Create `tests/test_geometry_clamp_count.py`.
**AC:** `build_geometry` keeps every output point inside the frame and sets `clamped=True` only when a point moved; `process_page` returns a `PageOutcome` whose `clamped` counts clamped detections. **Covers:** AD-2 (F-18), FR-3.

- Step 1 `tests/test_geometry_clamp_count.py`:
```python
import numpy as np, pytest
from barcode_detector.core.geometry import PageFrame, Pt
from barcode_detector.core.page_pipeline import build_geometry
from barcode_detector.core.render import Raster

pytestmark = pytest.mark.req("AD-2", "FR-3")
R = Raster(np.zeros((100, 100), np.uint8), PageFrame.from_box((0, 0, 100, 100), 0), 72)

def test_outside_points_are_clamped_and_flagged():
    g = build_geometry(R, (Pt(-4, 10), Pt(50, 10), Pt(50, 60), Pt(-4, 60)))
    assert g.clamped and all(0 <= p.x <= 100 and 0 <= p.y <= 100 for p in g.polygon_pt)
    assert g.bbox_pt[0] == 0

def test_inside_points_are_untouched():
    assert build_geometry(R, (Pt(5, 5), Pt(20, 5), Pt(20, 20), Pt(5, 20))).clamped is False
```
Also change `tests/test_page_pipeline.py` to read `res = process_page(...).result` and assert `outcome.clamped == 0`.
- Step 2 (RED): `python -m pytest tests/test_geometry_clamp_count.py tests/test_page_pipeline.py -q` -> `AttributeError: 'PageResult' object has no attribute 'result'`.
- Step 3 edit `page_pipeline.py`: add
```python
@dataclass(frozen=True)
class PageOutcome:
    result: PageResult
    clamped: int = 0
    capped: int = 0
```
and have `process_page` return `PageOutcome(result, clamped=sum(g.clamped for _, g in built))`.
- Step 4 (GREEN): both files pass.
- Step 5: checkpoint (`feat(core): count clamped detections`).

### M3-T12 `detect`: per-page status, `complete`, limits, zero-detection pages

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `src/barcode_detector/core/pipeline.py`, `tests/test_detect.py`.
**AC:** `detect` returns one `PageResult` per page; a page failure becomes `status=error` with a page-level code (other errors map to `page_failed`) and later pages still run; a PDF over 20 pages raises `page_limit_exceeded`; a page without codes is `ok` with no detections; `complete` is true only when every page is `ok`. **Covers:** FR-1, AD-1, AD-7, OQ-13.

- Step 1 `tests/test_detect.py`:
```python
import pytest
from barcode_detector.core.errors import DetectorError, ErrorCode
from barcode_detector.core.models import PageResult, PageStatus
from barcode_detector.core.page_pipeline import PageOutcome
from barcode_detector.core.pipeline import detect
from support.pdfgen import PdfBuilder, draw_code

pytestmark = pytest.mark.req("FR-1", "AD-1", "AD-7")

class Stub:
    def __init__(self, n, fail=None):
        self.page_count, self.fail = n, fail or {}
    def __call__(self, pdf, settings):
        return self
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False
    def page(self, i):
        if i in self.fail:
            raise self.fail[i]
        return PageOutcome(PageResult(page=i + 1, status=PageStatus.NOT_PROCESSED))

def test_failures_become_page_errors_and_processing_continues(fast_settings):
    stub = Stub(4, {1: DetectorError(ErrorCode.PAGE_TOO_LARGE), 2: RuntimeError("CANARY-leak"), 3: DetectorError(ErrorCode.INVALID_PDF)})
    r = detect(b"x", fast_settings, runner_factory=stub)
    assert [p.status for p in r.pages] == [PageStatus.NOT_PROCESSED, PageStatus.ERROR, PageStatus.ERROR, PageStatus.ERROR]
    assert [p.error_code for p in r.pages[1:]] == [ErrorCode.PAGE_TOO_LARGE, ErrorCode.PAGE_FAILED, ErrorCode.PAGE_FAILED]
    assert r.complete is False and r.page_count == 4

def test_page_limit_is_enforced(fast_settings):
    with pytest.raises(DetectorError) as e:
        detect(b"x", fast_settings, runner_factory=Stub(21))
    assert e.value.code is ErrorCode.PAGE_LIMIT_EXCEEDED

def test_real_pdf_with_an_empty_page_is_complete_and_ok(fast_settings):
    b = PdfBuilder(); draw_code(b.add_page(width=200, height=200), "qr", "DET-1", (30, 30, 110, 110)); b.add_page(width=200, height=200)
    r = detect(b.build(), fast_settings)
    assert [p.status for p in r.pages] == [PageStatus.OK, PageStatus.OK] and r.complete
    assert len(r.pages[0].detections) >= 1 and r.pages[1].detections == ()
    assert len(r.request_id) == 32 and r.config_hash == fast_settings.config_hash() and r.render_dpi == fast_settings.render_dpi
```
- Step 2 (RED): `python -m pytest tests/test_detect.py -q` -> `ModuleNotFoundError: ...pipeline`.
- Step 3 `core/pipeline.py`:
```python
"""core.detect: the single detection entry point (AD-1)."""
from barcode_detector.core import page_pipeline
from barcode_detector.core.errors import DetectorError, ErrorCode
from barcode_detector.core.limits import check_page_count
from barcode_detector.core.models import DetectionResult, PageResult, PageStatus
from barcode_detector.core.render import load_document
from barcode_detector.core.settings import Settings
from barcode_detector.core.telemetry import new_request_id

PAGE_CODES = {ErrorCode.PAGE_TIMEOUT, ErrorCode.PAGE_CRASHED, ErrorCode.PAGE_MEMORY_EXCEEDED, ErrorCode.PAGE_TOO_LARGE,
              ErrorCode.PAGE_FAILED}


class InProcessRunner:
    def __init__(self, pdf_bytes: bytes, settings):
        self._bytes, self._settings, self._doc = pdf_bytes, settings, None
        self.page_count = 0

    def __enter__(self):
        self._doc = load_document(self._bytes)
        self.page_count = len(self._doc)
        return self

    def __exit__(self, *exc):
        self._doc.close()
        return False

    def page(self, index: int):
        return page_pipeline.process_page(self._doc, index, self._settings)


def detect(pdf_bytes: bytes, settings: Settings | None = None, *, runner_factory=None) -> DetectionResult:
    settings = settings or Settings()
    factory = runner_factory or InProcessRunner
    pages = []
    with factory(pdf_bytes, settings) as run:
        check_page_count(settings.limits, run.page_count)
        for i in range(run.page_count):
            try:
                pages.append(run.page(i).result)
            except DetectorError as e:
                code = e.code if e.code in PAGE_CODES else ErrorCode.PAGE_FAILED
                pages.append(PageResult(page=i + 1, status=PageStatus.ERROR, error_code=code))
            except Exception:
                pages.append(PageResult(page=i + 1, status=PageStatus.ERROR, error_code=ErrorCode.PAGE_FAILED))
        count = run.page_count
    return DetectionResult(request_id=new_request_id(), config_hash=settings.config_hash(), render_dpi=settings.render_dpi,
                           page_count=count, pages=tuple(pages))
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): detect with per-page status`).

### M3-T13 Public surface and import-boundary test

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/__init__.py`; Create `tests/support/boundary.py`, `tests/test_import_boundary.py`.
**AC:** `core/__init__` exports only `detect`, the result models, `Settings`, `geometry` and `render`; the boundary checker reports a planted violation for each rule (core importing an adapter, web framework or network library; an adapter importing a pipeline internal; a wrong `__all__`) and reports none on the real tree. **Covers:** AD-1, AD-12.

- Step 1 `tests/test_import_boundary.py`:
```python
import pathlib
import pytest
from support.boundary import check_import_boundary

pytestmark = pytest.mark.req("AD-1", "AD-12")
SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "barcode_detector"

def _plant(tmp_path, rel, text):
    f = tmp_path / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    return tmp_path

@pytest.mark.parametrize("rel,text", [
    ("core/x.py", "import barcode_detector.adapters.azure.handler\n"),
    ("core/x.py", "import azure.functions\n"),
    ("core/x.py", "import requests\n"),
    ("core/x.py", "from http.server import HTTPServer\n"),
    ("adapters/azure/x.py", "from barcode_detector.core.fusion import fuse\n"),
    ("adapters/ui_server/x.py", "from barcode_detector.core.pipeline import detect\n"),
    ("benchmark/x.py", "from barcode_detector.core.passes import pass1\n"),
    ("core/__init__.py", "__all__ = ['detect', 'fuse']\n"),
])
def test_planted_violations_are_reported(tmp_path, rel, text):
    assert check_import_boundary(_plant(tmp_path, rel, text))

def test_core_public_surface_is_exact():
    import barcode_detector.core as core
    assert set(core.__all__) == {"detect", "DetectionResult", "PageResult", "Detection", "Settings", "geometry", "render"}

def test_real_tree_has_no_violations():
    assert check_import_boundary(SRC) == []
```
- Step 2 (RED): `python -m pytest tests/test_import_boundary.py -q` -> `ModuleNotFoundError: support.boundary`.
- Step 3 `tests/support/boundary.py`:
```python
import ast, pathlib

from support.astscan import find_imports

INTERNAL = {"passes", "fusion", "other_lines", "pipeline", "page_pipeline", "runner", "worker", "rules", "threads",
            "netguard", "deadline", "envload"}
ALLOWED_EXPORTS = {"detect", "DetectionResult", "PageResult", "Detection", "Settings", "geometry", "render"}
CORE_FORBIDDEN = ("barcode_detector.adapters", "barcode_detector.benchmark", "barcode_detector.groundtruth", "azure",
                  "flask", "fastapi", "requests", "httpx", "aiohttp", "http.client", "http.server", "urllib.request", "socketserver")


def _layer(rel: str) -> str:
    return rel.split("/")[0] if rel.count("/") else "(top)"


def check_import_boundary(src_root) -> list:
    src_root, bad = pathlib.Path(src_root), []
    for rel, line, mod in find_imports(src_root):
        layer = _layer(rel)
        if layer == "core" and any(mod == f or mod.startswith(f + ".") for f in CORE_FORBIDDEN):
            bad.append(f"{rel}:{line} core imports {mod.split('.')[0]}")
        if layer != "core" and mod.startswith("barcode_detector.core."):
            sub = mod.split(".")[2]
            if sub in INTERNAL:
                bad.append(f"{rel}:{line} imports core internal {sub}")
    init = src_root / "core" / "__init__.py"
    if init.exists():
        tree = ast.parse(init.read_text(encoding="utf-8"))
        for n in tree.body:
            if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "__all__" for t in n.targets):
                names = {e.value for e in n.value.elts}
                if not names <= ALLOWED_EXPORTS:
                    bad.append(f"core/__init__.py exports {sorted(names - ALLOWED_EXPORTS)}")
    return bad
```
`core/__init__.py`:
```python
from barcode_detector.core import geometry, render
from barcode_detector.core.models import Detection, DetectionResult, PageResult
from barcode_detector.core.pipeline import detect
from barcode_detector.core.settings import Settings

__all__ = ["detect", "DetectionResult", "PageResult", "Detection", "Settings", "geometry", "render"]
```
- Step 4 (GREEN): passes; `python -m pytest tests -q` stays green (the circular-import risk shows here if `core/__init__` imports before submodules are ready).
- Step 5: checkpoint (`feat(core): public surface and import boundary test`).

### M3-T14 Wire passes 2 and 3: one code once, damaged code still returned

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/page_pipeline.py`; Create `tests/test_detect_codes.py`.
**AC:** Through `detect`, a code found by several passes is one detection; a deliberately damaged DataMatrix is one detection with `decoded=false`, type `unknown`, no text; two adjacent distinct QR codes are two detections; `PageOutcome.capped` counts passes that hit a cap. **Covers:** FR-4, FR-5, AD-4.

- Step 1 `tests/test_detect_codes.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.pipeline import detect
from barcode_detector.core.sensitive import Sensitive
from support.pdfgen import PdfBuilder, draw_code

pytestmark = pytest.mark.req("FR-4", "FR-5", "AD-4")

def _s(base):
    return dataclasses.replace(base, render_dpi=200, tile_size_px=400, tile_overlap_px=100)

def _page(fn):
    b = PdfBuilder(); fn(b.add_page(width=240, height=240)); return b.build()

def test_a_code_found_by_several_passes_is_reported_once(fast_settings):
    r = detect(_page(lambda p: draw_code(p, "datamatrix", "ONCE-1", (30, 30, 90, 90))), _s(fast_settings))
    codes = r.pages[0].detections
    assert len(codes) == 1 and codes[0].text == Sensitive(b"ONCE-1")

def test_damaged_code_is_returned_undecoded(fast_settings):
    def draw(p):
        draw_code(p, "datamatrix", "DMG-1", (60, 60, 120, 120)); p.fill_rect(60, 60, 75, 120, gray=1.0)
    (d,) = detect(_page(draw), _s(fast_settings)).pages[0].detections
    assert d.decoded is False and d.text is None and d.type_value == "unknown" and 0 <= d.confidence <= 1

def test_adjacent_distinct_codes_stay_distinct(fast_settings):
    def draw(p):
        draw_code(p, "qr", "LEFT-1", (20, 40, 100, 120)); draw_code(p, "qr", "RIGHT-2", (106, 40, 186, 120))
    dets = detect(_page(draw), _s(fast_settings)).pages[0].detections
    assert len(dets) == 2 and all(d.decoded for d in dets)
```
- Step 2 (RED): `python -m pytest tests/test_detect_codes.py -q` -> the damaged-code test fails: `ValueError: not enough values to unpack` (no pass 3 yet).
- Step 3 edit `process_page`: after pass 1 add
```python
        cands = list(pass1.run(raster, settings).candidates)
        r2 = pass2.run(raster, settings)
        cands += r2.candidates
        covered = [bbox_of(c.polygon_px) for c in cands if c.decoded]
        r3 = pass3.run(raster, covered, settings)
        cands += r3.candidates
        built = [_barcode(raster, f) for f in fuse(cands, settings)]
```
and return `PageOutcome(result, clamped=..., capped=int(r2.capped) + int(r3.capped))`; import `pass2`, `pass3`.
- Step 4 (GREEN): passes. If the adjacent-codes test finds one merged detection, the fusion threshold or the quiet-zone assumption is wrong: report the IoU values, do not weaken the assertion.
- Step 5: checkpoint (`feat(core): wire passes 2 and 3`).

### M3-T15 Deterministic results, config hash echo and single-threaded run

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/page_pipeline.py`; Create `tests/test_detect_determinism.py`.
**AC:** Two `detect` runs on one PDF are equal except for `request_id`; the result echoes the config hash, which changes when a detection-affecting setting changes; OpenCV reports one thread after `detect` even if it was set higher before. **Covers:** AD-6, FR-15.

- Step 1 `tests/test_detect_determinism.py`:
```python
import dataclasses
import cv2, pytest
from barcode_detector.core.pipeline import detect
from support.pdfgen import PdfBuilder, draw_code

pytestmark = pytest.mark.req("AD-6", "FR-15")

def _pdf():
    b = PdfBuilder(); p = b.add_page(width=240, height=240)
    draw_code(p, "qr", "DET-1", (30, 30, 110, 110)); draw_code(p, "datamatrix", "DET-2", (130, 130, 190, 190))
    return b.build()

def test_repeat_runs_are_equal_except_request_id(fast_settings):
    s = dataclasses.replace(fast_settings, render_dpi=200)
    a, b = detect(_pdf(), s), detect(_pdf(), s)
    assert a.request_id != b.request_id
    assert dataclasses.replace(a, request_id="") == dataclasses.replace(b, request_id="")

def test_hash_changes_with_detection_settings(fast_settings):
    s2 = dataclasses.replace(fast_settings, fusion_iou_threshold=0.4)
    assert detect(_pdf(), fast_settings).config_hash != detect(_pdf(), s2).config_hash

def test_run_is_single_threaded(fast_settings):
    cv2.setNumThreads(4)
    detect(_pdf(), dataclasses.replace(fast_settings, render_dpi=150))
    assert cv2.getNumThreads() == 1
```
- Step 2 (RED): `python -m pytest tests/test_detect_determinism.py -q` -> `assert 4 == 1` in `test_run_is_single_threaded`.
- Step 3 edit `process_page`: call `pin_cv2()` (from `core.threads`) as its first statement.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): single-threaded page processing`).
