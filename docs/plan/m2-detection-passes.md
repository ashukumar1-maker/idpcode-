# M2 — Render, detection passes and rules

**Part of:** `docs/plan/plan-index.md`. **Depends on:** M1. **Blocks:** M3.

**Goal.** Render each page once with pypdfium2 and implement passes 1 to 3 of the architecture (AD-3, AD-4) as ports that return raw candidates in base-raster pixels. No merging, scoring or page assembly happens here (that is `fusion`, M3).

**Exit criteria.** Each pass returns candidates in base-raster pixels with provenance; tile, upscale and inversion mappings are proven; caps stop work without exceptions; pass 3 emits undecoded regions only through the shape, contrast and edge-mark rules; repeated runs are identical.

**Execution notes.** Settings fields are added by the task that needs them, with a defaults assertion in that task's test. Numeric defaults are provisional starting values (spec assumption A-4); they are tuned only against synthetic fixtures by the agent, and against the Sample Set only by the operator (M8-T10). The zxing-cpp result attribute names follow DR-005; adjust `core/passes/decode.py` only.

---

### M2-T01 Document loading, page frame and error mapping

**Required skills/MCPs:** provana-tdd; [PII] (errors carry codes only).
**Files:** Create `src/barcode_detector/core/render.py`, `tests/test_render_open.py`.
**AC:** `load_document` maps non-PDF, truncated and empty input to `invalid_pdf` and a password-protected PDF to `encrypted_pdf`; `page_frame` equals the builder's frame for `/Rotate` 0/90/180/270 with and without a crop box. **Covers:** FR-1, AD-2, AD-3, AD-7.

- Step 1 `tests/test_render_open.py`:
```python
import pytest
from barcode_detector.core.errors import DetectorError, ErrorCode
from barcode_detector.core.render import open_document, page_frame
from support.pdfgen import PdfBuilder, not_a_pdf, password_protected, truncated

pytestmark = pytest.mark.req("FR-1", "AD-2", "AD-3", "AD-7")

def _good():
    b = PdfBuilder(); b.add_page(); return b.build()

@pytest.mark.parametrize("data,code", [(not_a_pdf(), ErrorCode.INVALID_PDF), (b"", ErrorCode.INVALID_PDF),
                                       (truncated(_good()), ErrorCode.INVALID_PDF),
                                       (password_protected(), ErrorCode.ENCRYPTED_PDF)],
                         ids=["not-a-pdf", "empty", "truncated", "password"])
def test_bad_input_maps_to_stable_codes(data, code):
    with pytest.raises(DetectorError) as e:
        with open_document(data):
            pass
    assert e.value.code is code

@pytest.mark.parametrize("rot", [0, 90, 180, 270])
@pytest.mark.parametrize("crop", [None, (20.0, 30.0, 180.0, 170.0)], ids=["nocrop", "crop"])
def test_frame_matches_the_builders_frame(rot, crop):
    b = PdfBuilder(); p = b.add_page(width=200, height=200, rotate=rot, cropbox=crop)
    with open_document(b.build()) as doc:
        got, want = page_frame(doc[0]), p.frame()
    assert got.rotation == want.rotation
    assert got.width_pt == pytest.approx(want.width_pt) and got.height_pt == pytest.approx(want.height_pt)
    assert got.box == pytest.approx(want.box)
```
- Step 2 (RED): `python -m pytest tests/test_render_open.py -q` -> `ModuleNotFoundError: barcode_detector.core.render`.
- Step 3 `src/barcode_detector/core/render.py`:
```python
"""The only module that opens PDFs or renders pages (AD-3). The PDF engine is the only decoder of caller input."""
from contextlib import contextmanager

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

from barcode_detector.core.errors import DetectorError, ErrorCode
from barcode_detector.core.geometry import PageFrame


def load_document(pdf_bytes: bytes):
    """Open from bytes (never a path). Errors become stable codes; no engine text is kept."""
    try:
        return pdfium.PdfDocument(pdf_bytes)
    except pdfium.PdfiumError as e:
        code = ErrorCode.ENCRYPTED_PDF if getattr(e, "err_code", None) == pdfium_raw.FPDF_ERR_PASSWORD else ErrorCode.INVALID_PDF
        raise DetectorError(code) from None
    except Exception:
        raise DetectorError(ErrorCode.INVALID_PDF) from None


@contextmanager
def open_document(pdf_bytes: bytes):
    doc = load_document(pdf_bytes)
    try:
        yield doc
    finally:
        doc.close()


def page_frame(page) -> PageFrame:
    return PageFrame.from_box(tuple(page.get_bbox()), page.get_rotation())
```
(Names `get_bbox`/`get_rotation` and the error attribute are confirmed by DR-008/DR-010.)
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): document loading, frame, error mapping`).

### M2-T02 Render once at the base DPI, per-axis scale, no form environment

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/render.py`; Create `tests/support/rasters.py`, `tests/test_render_page.py`.
**AC:** `render_page` returns a grayscale `uint8` raster plus its frame; pixel coordinates converted with `px_to_pt` land a drawn rectangle within 1 pt on a rotated, cropped page; pdfium form environment is never initialised. **Covers:** AD-2, AD-3, CON-3.

- Step 1 `tests/test_render_page.py`:
```python
import numpy as np, pypdfium2 as pdfium, pytest
from barcode_detector.core.geometry import Px, px_to_pt
from barcode_detector.core.render import open_document, page_frame, render_page
from support.pdfgen import PdfBuilder

pytestmark = pytest.mark.req("AD-2", "AD-3", "CON-3")

def _page(rot=90, crop=(20.0, 30.0, 180.0, 170.0)):
    b = PdfBuilder(); p = b.add_page(width=200, height=200, rotate=rot, cropbox=crop)
    p.fill_rect(40, 60, 100, 90)
    return b.build()

def test_raster_is_grayscale_uint8_with_the_frame_attached():
    with open_document(_page()) as doc:
        r = render_page(doc[0], page_frame(doc[0]), 300)
    assert r.pixels.dtype == np.uint8 and r.pixels.ndim == 2 and r.dpi == 300
    assert r.size == (r.pixels.shape[1], r.pixels.shape[0])
    assert abs(r.size[0] - r.frame.width_pt * 300 / 72) < 1.5

def test_pixel_coordinates_map_back_to_the_drawn_rectangle():
    with open_document(_page()) as doc:
        r = render_page(doc[0], page_frame(doc[0]), 300)
    ys, xs = np.where(r.pixels < 128)
    tl = px_to_pt(r.frame, r.size, Px(xs.min(), ys.min())); br = px_to_pt(r.frame, r.size, Px(xs.max() + 1, ys.max() + 1))
    assert all(abs(g - w) <= 1.0 for g, w in zip((tl.x, tl.y, br.x, br.y), (40, 60, 100, 90)))

def test_form_environment_is_never_initialised(monkeypatch):
    def boom(self, *a, **k):
        raise AssertionError("init_forms called")
    monkeypatch.setattr(pdfium.PdfDocument, "init_forms", boom)
    with open_document(_page(0, None)) as doc:
        render_page(doc[0], page_frame(doc[0]), 150)

def test_raster_outlives_the_document():
    with open_document(_page(0, None)) as doc:
        r = render_page(doc[0], page_frame(doc[0]), 150)
    assert int(r.pixels.min()) < 128            # the copy is still readable after the document is closed
```
- Step 2 (RED): `python -m pytest tests/test_render_page.py -q` -> `ImportError: cannot import name 'render_page'`.
- Step 3 append to `render.py` (add imports `import numpy as np`, `from dataclasses import dataclass`):
```python
@dataclass(frozen=True)
class Raster:
    pixels: np.ndarray
    frame: PageFrame
    dpi: int

    @property
    def size(self) -> tuple:
        return (self.pixels.shape[1], self.pixels.shape[0])      # (width_px, height_px) of the ACTUAL raster


def render_page(page, frame: PageFrame, dpi: int) -> Raster:
    bitmap = page.render(scale=dpi / 72.0, grayscale=True, may_draw_forms=False)
    arr = bitmap.to_numpy().copy()
    if arr.ndim == 3:
        arr = arr[..., 0]
    return Raster(np.ascontiguousarray(arr), frame, dpi)
```
Create `tests/support/rasters.py`:
```python
import numpy as np
from barcode_detector.core.render import Raster, open_document, page_frame, render_page
from support.modules import modules


def render_first_page(pdf_bytes: bytes, dpi: int = 300, limits=None) -> Raster:
    with open_document(pdf_bytes) as doc:
        return render_page(doc[0], page_frame(doc[0]), dpi) if limits is None else render_page(doc[0], page_frame(doc[0]), dpi, limits)


def code_raster(kind: str, text: str, px_per_module: int = 6, quiet: int = 4) -> np.ndarray:
    """Standalone uint8 image (0 = dark) of a code with a quiet zone; for decoder unit tests without a PDF."""
    m = modules(kind, text)
    big = np.kron(1 - m, np.ones((px_per_module * (1 if m.shape[0] > 1 else 8), px_per_module), dtype=np.uint8)) * 255
    return np.pad(big, quiet * px_per_module, constant_values=255).astype(np.uint8)
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): render once at base DPI`).

### M2-T03 Raster pixel cap before render

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/render.py`; Create `tests/test_render_cap.py`.
**AC:** A page whose raster would exceed `max_raster_pixels` raises `PAGE_TOO_LARGE` before `page.render` is called. **Covers:** AD-8, FR-1 (F-8).

- Step 1 `tests/test_render_cap.py`:
```python
import math
import pytest
from barcode_detector.core.errors import DetectorError, ErrorCode
from barcode_detector.core.geometry import PageFrame
from barcode_detector.core.limits import Limits
from barcode_detector.core.render import render_page

pytestmark = pytest.mark.req("AD-8", "FR-1")

class NeverRender:
    def render(self, *a, **k):
        raise AssertionError("render must not run")

def test_over_cap_is_rejected_before_rendering():
    frame = PageFrame.from_box((0, 0, 522, 1008), 0)
    with pytest.raises(DetectorError) as e:
        render_page(NeverRender(), frame, 400, Limits(max_raster_pixels=10_000_000))
    assert e.value.code is ErrorCode.PAGE_TOO_LARGE

def test_default_cap_admits_a_statement_page_at_400_dpi():
    frame = PageFrame.from_box((0, 0, 522, 1008), 0)
    assert math.ceil(522 * 400 / 72) * math.ceil(1008 * 400 / 72) < Limits().max_raster_pixels
```
- Step 2 (RED): `python -m pytest tests/test_render_cap.py -q` -> `TypeError: render_page() takes 3 positional arguments but 4 were given`.
- Step 3 edit `render.py`: import `math`, `Limits`, `check_raster_pixels`; change the signature and add the check first:
```python
def render_page(page, frame: PageFrame, dpi: int, limits: Limits | None = None) -> Raster:
    scale = dpi / 72.0
    check_raster_pixels(limits or Limits(), math.ceil(frame.width_pt * scale), math.ceil(frame.height_pt * scale))
    bitmap = page.render(scale=scale, grayscale=True, may_draw_forms=False)
    ...
```
- Step 4 (GREEN): passes, and `python -m pytest tests/test_render_page.py tests/test_render_cap.py -q` stays green.
- Step 5: checkpoint (`feat(core): raster pixel cap before render`).

### M2-T04 Decode adapter and shared pass types

**Required skills/MCPs:** provana-tdd; [PII] (decoded bytes are wrapped immediately).
**Files:** Create `src/barcode_detector/core/passes/__init__.py` (empty), `src/barcode_detector/core/passes/types.py`, `src/barcode_detector/core/passes/decode.py`, `tests/test_decode_adapter.py`.
**AC:** `decode_image` returns the symbology, a 4-point pixel polygon and the raw bytes of a decoded code; `map_format` maps zxing-cpp format names to `Symbology` and unknown names to `unknown`. **Covers:** AD-4, CON-1.

- Step 1 `tests/test_decode_adapter.py`:
```python
import types
import pytest
from barcode_detector.core.models import Symbology
from barcode_detector.core.passes.decode import decode_image, map_format
from support.rasters import code_raster

pytestmark = pytest.mark.req("AD-4", "CON-1")

@pytest.mark.parametrize("name,expected", [("QRCode", Symbology.QR), ("DataMatrix", Symbology.DATAMATRIX), ("EAN13", Symbology.EAN13),
                                           ("Code128", Symbology.CODE128), ("PDF417", Symbology.PDF417),
                                           ("SomethingNew", Symbology.UNKNOWN)])
def test_format_names_map_to_symbology(name, expected):
    assert map_format(types.SimpleNamespace(name=name)) is expected

def test_decodes_a_qr_with_polygon_and_bytes():
    img = code_raster("qr", "DEC-QR-1")
    (d,) = decode_image(img)
    assert d.symbology is Symbology.QR and d.data == b"DEC-QR-1" and len(d.polygon) == 4
    h, w = img.shape
    assert all(0 <= p.x <= w and 0 <= p.y <= h for p in d.polygon)

def test_blank_image_returns_nothing():
    import numpy as np
    assert decode_image(np.full((100, 100), 255, dtype=np.uint8)) == []
```
- Step 2 (RED): `python -m pytest tests/test_decode_adapter.py -q` -> `ModuleNotFoundError: ...passes.decode`.
- Step 3 `core/passes/types.py`:
```python
from dataclasses import dataclass

from barcode_detector.core.models import Symbology
from barcode_detector.core.sensitive import Sensitive


@dataclass(frozen=True)
class RawCandidate:
    symbology: Symbology
    polygon_px: tuple            # 4 Px in base-raster pixels
    text: Sensitive | None       # None when undecoded
    provenance: str              # "p1", "p2:t3:s2.0", "p2:inv", "p3"
    quality: float = 1.0         # 0..1 shape/contrast score, used only by fusion

    @property
    def decoded(self) -> bool:
        return self.text is not None


@dataclass(frozen=True)
class PassResult:
    candidates: tuple
    capped: bool = False         # a work cap stopped the pass early
```
`core/passes/decode.py` (attribute names per DR-005):
```python
from dataclasses import dataclass

import zxingcpp

from barcode_detector.core.geometry import Px
from barcode_detector.core.models import Symbology

_MAP = {"qrcode": Symbology.QR, "microqrcode": Symbology.MICROQR, "rmqrcode": Symbology.RMQR,
        "datamatrix": Symbology.DATAMATRIX, "aztec": Symbology.AZTEC, "pdf417": Symbology.PDF417,
        "maxicode": Symbology.MAXICODE, "code128": Symbology.CODE128, "code39": Symbology.CODE39,
        "code93": Symbology.CODE93, "codabar": Symbology.CODABAR, "itf": Symbology.ITF, "ean8": Symbology.EAN8,
        "ean13": Symbology.EAN13, "upca": Symbology.UPCA, "upce": Symbology.UPCE, "databar": Symbology.DATABAR,
        "databarexpanded": Symbology.DATABAR_EXPANDED, "databarlimited": Symbology.DATABAR_LIMITED,
        "dxfilmedge": Symbology.DXFILMEDGE}


def map_format(fmt) -> Symbology:
    name = str(getattr(fmt, "name", fmt)).lower().replace("_", "")
    return _MAP.get(name, Symbology.UNKNOWN)


@dataclass(frozen=True)
class Decoded:
    symbology: Symbology
    polygon: tuple               # 4 Px as reported by the decoder
    data: bytes | None


def decode_image(img) -> list:
    """The only call into zxing-cpp. `img` is a contiguous uint8 2-D array."""
    out = []
    for r in zxingcpp.read_barcodes(img, try_rotate=True, try_downscale=True):
        pos = r.position
        poly = tuple(Px(float(c.x), float(c.y)) for c in (pos.top_left, pos.top_right, pos.bottom_right, pos.bottom_left))
        out.append(Decoded(map_format(r.format), poly, bytes(r.bytes)))
    return out
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): decode adapter and pass types`).

### M2-T05 Pass 1: full-page decode of every symbology, vector and raster

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/core/passes/pass1.py`, `tests/test_pass1.py`.
**AC:** On a synthetic page, pass 1 returns exactly one candidate with the right symbology, decoded text and provenance `p1` for each of qr, datamatrix, code128, code39 and pdf417, drawn as vector and as an embedded image. **Covers:** FR-2, AD-4, OQ-11.

- Step 1 `tests/test_pass1.py`:
```python
import pytest
from barcode_detector.core.models import Symbology
from barcode_detector.core.passes import pass1
from barcode_detector.core.sensitive import Sensitive
from support.pdfgen import PdfBuilder, draw_code, draw_code_image
from support.rasters import render_first_page

pytestmark = pytest.mark.req("FR-2", "AD-4", "OQ-11")
CASES = [("qr", (30, 30, 110, 110), Symbology.QR), ("datamatrix", (30, 30, 90, 90), Symbology.DATAMATRIX),
         ("code128", (20, 40, 180, 80), Symbology.CODE128), ("code39", (20, 40, 200, 80), Symbology.CODE39),
         ("pdf417", (20, 40, 200, 90), Symbology.PDF417)]

@pytest.mark.parametrize("draw", [draw_code, draw_code_image], ids=["vector", "raster"])
@pytest.mark.parametrize("kind,bbox,sym", CASES)
def test_one_candidate_per_code(kind, bbox, sym, draw, fast_settings):
    b = PdfBuilder(); p = b.add_page(width=240, height=240)
    draw(p, kind, "P1-" + kind.upper(), bbox)
    res = pass1.run(render_first_page(b.build()), fast_settings)
    assert len(res.candidates) == 1
    c = res.candidates[0]
    assert c.symbology is sym and c.text == Sensitive(("P1-" + kind.upper()).encode()) and c.provenance == "p1"
    assert len(c.polygon_px) == 4 and not res.capped
```
- Step 2 (RED): `python -m pytest tests/test_pass1.py -q` -> `ImportError: cannot import name 'pass1'`.
- Step 3 `core/passes/pass1.py`:
```python
from barcode_detector.core.passes.decode import decode_image
from barcode_detector.core.passes.types import PassResult, RawCandidate
from barcode_detector.core.sensitive import Sensitive


def run(raster, settings, decode=decode_image) -> PassResult:
    """Pass 1: full-page decode, all formats."""
    cands = tuple(RawCandidate(d.symbology, d.polygon, Sensitive(d.data) if d.data is not None else None, "p1")
                  for d in decode(raster.pixels))
    return PassResult(cands)
```
- Step 4 (GREEN): all ten cases pass. A case that fails is a finding: report symbology and render mode, do not drop the case.
- Step 5: checkpoint (`feat(core): pass 1 full-page decode`).

### M2-T06 Pass 1 polygons: canonical order and correct Page Points on rotated, cropped pages

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/passes/pass1.py`; Create `tests/test_pass1_geometry.py`.
**AC:** Pass-1 polygons are clockwise starting at the smallest `(y, x)`, and converted with `px_to_pt` their bounding box has IoU >= 0.85 with the placed code on `/Rotate` 0/90/180/270 pages, with and without a crop box. **Covers:** FR-3, SM-3, AD-2.

- Step 1 `tests/test_pass1_geometry.py`:
```python
import pytest
from barcode_detector.core.geometry import Pt, bbox_of, iou_bbox, px_to_pt
from barcode_detector.core.passes import pass1
from support.pdfgen import PdfBuilder, draw_code
from support.rasters import render_first_page

pytestmark = pytest.mark.req("FR-3", "AD-2")
BBOX = (40.0, 40.0, 110.0, 110.0)

def _shoelace(poly):
    return sum(a.x * b.y - b.x * a.y for a, b in zip(poly, poly[1:] + poly[:1]))

@pytest.mark.parametrize("rot", [0, 90, 180, 270])
@pytest.mark.parametrize("crop", [None, (20.0, 30.0, 180.0, 170.0)], ids=["nocrop", "crop"])
def test_polygon_is_canonical_and_lands_on_the_code(rot, crop, fast_settings):
    b = PdfBuilder(); p = b.add_page(width=200, height=200, rotate=rot, cropbox=crop)
    draw_code(p, "qr", "GEO-1", BBOX)
    r = render_first_page(b.build())
    (c,) = pass1.run(r, fast_settings).candidates
    poly_pt = tuple(px_to_pt(r.frame, r.size, q) for q in c.polygon_px)
    assert _shoelace(poly_pt) > 0                                              # clockwise in a y-down frame
    first = min(poly_pt, key=lambda q: (round(q.y, 2), round(q.x, 2)))
    assert poly_pt[0] == first
    assert iou_bbox(bbox_of(poly_pt), BBOX) >= 0.85
```
- Step 2 (RED): `python -m pytest tests/test_pass1_geometry.py -q` -> assertion failure on the clockwise/first-vertex checks for at least one rotation (decoder corners follow the symbol's own orientation).
- Step 3 edit `pass1.py`: import `order_polygon` and use `order_polygon(d.polygon)` as the polygon in the candidate.
- Step 4 (GREEN): all eight cases pass.
- Step 5: checkpoint (`feat(core): canonical polygon order in pass 1`).

### M2-T07 Tiling helper

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/core/passes/tiling.py`; Modify `src/barcode_detector/core/settings.py`; Create `tests/test_tiling.py`.
**AC:** `tile_grid` covers every pixel with overlapping tiles ending flush with the raster edge, rejects an overlap not smaller than the tile, and `tile_polygon_to_base` maps tile-and-scale coordinates to base pixels. **Covers:** AD-3, AD-4.

- Step 1 `tests/test_tiling.py`:
```python
import numpy as np, pytest
from barcode_detector.core.geometry import Px
from barcode_detector.core.passes.tiling import Tile, tile_grid, tile_polygon_to_base
from barcode_detector.core.settings import Settings

pytestmark = pytest.mark.req("AD-3", "AD-4")

def test_grid_covers_everything_and_overlaps():
    tiles = tile_grid(1000, 600, 400, 100)
    mask = np.zeros((600, 1000), bool)
    for t in tiles:
        mask[t.y0:t.y1, t.x0:t.x1] = True
    assert mask.all() and tiles[-1].x1 == 1000 and tiles[-1].y1 == 600
    xs = sorted({t.x0 for t in tiles})
    assert all(b - a <= 300 for a, b in zip(xs, xs[1:]))          # step = size - overlap at most

def test_small_raster_is_one_tile():
    assert tile_grid(300, 200, 400, 100) == [Tile(0, 0, 300, 200)]

def test_overlap_must_be_smaller_than_tile():
    with pytest.raises(ValueError):
        tile_grid(1000, 1000, 400, 400)

def test_polygon_maps_back_with_offset_and_scale():
    out = tile_polygon_to_base((Px(40, 60), Px(80, 60), Px(80, 100), Px(40, 100)), Tile(100, 200, 500, 600), 2.0)
    assert out[0] == Px(120, 230) and out[2] == Px(140, 250)

def test_settings_defaults():
    s = Settings()
    assert (s.tile_size_px, s.tile_overlap_px) == (1024, 192)
```
- Step 2 (RED): `python -m pytest tests/test_tiling.py -q` -> `ModuleNotFoundError`.
- Step 3 `core/passes/tiling.py`:
```python
from dataclasses import dataclass

from barcode_detector.core.geometry import Px


@dataclass(frozen=True)
class Tile:
    x0: int
    y0: int
    x1: int
    y1: int


def _starts(total: int, size: int, step: int) -> list:
    if total <= size:
        return [0]
    return sorted(set(list(range(0, total - size, step)) + [total - size]))      # last tile flush with the edge


def tile_grid(width: int, height: int, size: int, overlap: int) -> list:
    if overlap >= size:
        raise ValueError("overlap must be smaller than the tile size")
    step = size - overlap
    return [Tile(x, y, min(x + size, width), min(y + size, height))
            for y in _starts(height, size, step) for x in _starts(width, size, step)]


def tile_polygon_to_base(polygon, tile: Tile, scale: float = 1.0) -> tuple:
    return tuple(Px(p.x / scale + tile.x0, p.y / scale + tile.y0) for p in polygon)
```
add to `Settings` (`settings.py`): `tile_size_px: int = 1024` and `tile_overlap_px: int = 192`.
- Step 4 (GREEN): passes; `python -m pytest tests/test_settings.py -q` stays green.
- Step 5: checkpoint (`feat(core): tiling helper`).

### M2-T08 Pass 2: tiles decoded, mapped back to base pixels

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/core/passes/pass2.py`; Create `tests/test_pass2_tiles.py`.
**AC:** A code in the lower-right of a page is found through tiles and its polygon, mapped to base pixels, converts to Page Points with IoU >= 0.85 against the placement; provenance names the tile. **Covers:** AD-3, AD-4, FR-5 (small-code path).

- Step 1 `tests/test_pass2_tiles.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.geometry import bbox_of, iou_bbox, px_to_pt
from barcode_detector.core.passes import pass2
from support.pdfgen import PdfBuilder, draw_code
from support.rasters import render_first_page

pytestmark = pytest.mark.req("AD-3", "AD-4")
BBOX = (150.0, 150.0, 210.0, 210.0)

def test_tile_candidates_are_in_base_pixels(fast_settings):
    s = dataclasses.replace(fast_settings, tile_size_px=300, tile_overlap_px=100)
    b = PdfBuilder(); p = b.add_page(width=240, height=240)
    draw_code(p, "datamatrix", "P2-TILE", BBOX)
    r = render_first_page(b.build(), dpi=150)
    res = pass2.run(r, s)
    hits = [c for c in res.candidates if c.provenance.startswith("p2:t")]
    assert hits
    poly = tuple(px_to_pt(r.frame, r.size, q) for q in hits[0].polygon_px)
    assert iou_bbox(bbox_of(poly), BBOX) >= 0.85
```
- Step 2 (RED): `python -m pytest tests/test_pass2_tiles.py -q` -> `ImportError: cannot import name 'pass2'`.
- Step 3 `core/passes/pass2.py` (tiles only):
```python
import numpy as np

from barcode_detector.core.geometry import order_polygon
from barcode_detector.core.passes.decode import decode_image
from barcode_detector.core.passes.tiling import tile_grid, tile_polygon_to_base
from barcode_detector.core.passes.types import PassResult, RawCandidate
from barcode_detector.core.sensitive import Sensitive


def _cand(d, prov, poly) -> RawCandidate:
    return RawCandidate(d.symbology, order_polygon(poly), Sensitive(d.data) if d.data is not None else None, prov)


def run(raster, settings, decode=decode_image) -> PassResult:
    """Pass 2: overlapping tiles (then upscale and invert, later tasks). Polygons are returned in base pixels."""
    gray = raster.pixels
    h, w = gray.shape
    out = []
    for i, t in enumerate(tile_grid(w, h, settings.tile_size_px, settings.tile_overlap_px)):
        crop = np.ascontiguousarray(gray[t.y0:t.y1, t.x0:t.x1])
        for d in decode(crop):
            out.append(_cand(d, f"p2:t{i}:s1.0", tile_polygon_to_base(d.polygon, t)))
    return PassResult(tuple(out))
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): pass 2 tiles`).

### M2-T09 Pass 2: upscaled tiles map back by the scale factor

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/passes/pass2.py`, `src/barcode_detector/core/settings.py`; Create `tests/test_pass2_upscale.py`.
**AC:** Each tile is also decoded at `upscale_factor`; a polygon reported in upscaled coordinates is divided by the factor and offset by the tile origin. **Covers:** AD-3, AD-4.

- Step 1 `tests/test_pass2_upscale.py`:
```python
import dataclasses
import numpy as np, pytest
from barcode_detector.core.geometry import PageFrame, Px
from barcode_detector.core.models import Symbology
from barcode_detector.core.passes import pass2
from barcode_detector.core.passes.decode import Decoded
from barcode_detector.core.render import Raster
from barcode_detector.core.settings import Settings

pytestmark = pytest.mark.req("AD-3", "AD-4")

def test_upscaled_polygon_maps_back_to_base_pixels(fast_settings):
    s = dataclasses.replace(fast_settings, tile_size_px=400, tile_overlap_px=0, upscale_factor=2.0, invert_pass=False)
    raster = Raster(np.full((400, 400), 255, np.uint8), PageFrame.from_box((0, 0, 400, 400), 0), 72)
    def fake(img):
        if img.shape == (800, 800):
            return [Decoded(Symbology.QR, (Px(200, 200), Px(400, 200), Px(400, 400), Px(200, 400)), b"X")]
        return []
    res = pass2.run(raster, s, decode=fake)
    (c,) = res.candidates
    assert c.polygon_px == (Px(100, 100), Px(200, 100), Px(200, 200), Px(100, 200)) and c.provenance == "p2:t0:s2.0"

def test_default_upscale_factor():
    assert Settings().upscale_factor == 2.0
```
- Step 2 (RED): `python -m pytest tests/test_pass2_upscale.py -q` -> `TypeError: ... unexpected keyword argument 'upscale_factor'` (and `invert_pass`).
- Step 3: add `upscale_factor: float = 2.0` and `invert_pass: bool = True` to `Settings`; edit `pass2.run` loop:
```python
        for scale in (1.0, settings.upscale_factor):
            img = crop if scale == 1.0 else cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            for d in decode(img):
                out.append(_cand(d, f"p2:t{i}:s{scale}", tile_polygon_to_base(d.polygon, t, scale)))
```
(add `import cv2`).
- Step 4 (GREEN): passes; `tests/test_pass2_tiles.py` still passes.
- Step 5: checkpoint (`feat(core): pass 2 upscale`).

### M2-T10 Pass 2: inverted pass

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/passes/pass2.py`, `tests/support/pdfgen.py`; Create `tests/test_pass2_invert.py`.
**AC:** A light-on-dark code is found by the inverted pass with provenance `p2:inv`, and the pass can be switched off with `invert_pass=False`. **Covers:** AD-4.

- Step 1 `tests/test_pass2_invert.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.passes import pass2
from barcode_detector.core.sensitive import Sensitive
from support.pdfgen import PdfBuilder, draw_code
from support.rasters import render_first_page

pytestmark = pytest.mark.req("AD-4")

def _page():
    b = PdfBuilder(); p = b.add_page(width=240, height=240)
    p.fill_rect(20, 20, 140, 140)                       # black panel including its own quiet zone
    draw_code(p, "qr", "P2-INV", (40, 40, 120, 120), ink=1.0)       # white modules on black
    return render_first_page(b.build())

def test_inverted_pass_finds_light_on_dark(fast_settings):
    res = pass2.run(_page(), fast_settings)
    assert any(c.provenance == "p2:inv" and c.text == Sensitive(b"P2-INV") for c in res.candidates)

def test_inverted_pass_can_be_disabled(fast_settings):
    res = pass2.run(_page(), dataclasses.replace(fast_settings, invert_pass=False))
    assert not any(c.provenance == "p2:inv" for c in res.candidates)
```
- Step 2 (RED): `python -m pytest tests/test_pass2_invert.py -q` -> `TypeError: draw_code() got an unexpected keyword argument 'ink'`.
- Step 3: in `tests/support/pdfgen.py` change `draw_code(page, kind, text, bbox_pt, ink: float = 0.0)` and the first op to `b"%.3f g" % ink`. In `pass2.run` after the tile loop add:
```python
    if settings.invert_pass:
        for d in decode(255 - gray):
            out.append(_cand(d, "p2:inv", d.polygon))
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): pass 2 inverted pass`).

### M2-T11 Pass 2: tile, derived-pixel and time-independent caps

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/passes/pass2.py`; Create `tests/test_pass2_caps.py`.
**AC:** When the tile count exceeds `max_tiles_per_pass` only that many tiles are decoded and `capped=True`; when the derived-pixel budget is exhausted the pass stops without raising and `capped=True`. **Covers:** AD-8 (F-9).

- Step 1 `tests/test_pass2_caps.py`:
```python
import dataclasses
import numpy as np, pytest
from barcode_detector.core.geometry import PageFrame
from barcode_detector.core.limits import Limits
from barcode_detector.core.passes import pass2
from barcode_detector.core.render import Raster

pytestmark = pytest.mark.req("AD-8")

def _raster(n=1000):
    return Raster(np.full((n, n), 255, np.uint8), PageFrame.from_box((0, 0, n, n), 0), 72)

def _settings(base, **lim):
    return dataclasses.replace(base, tile_size_px=300, tile_overlap_px=50, invert_pass=False, limits=Limits(**lim))

def test_tile_cap_limits_decode_calls(fast_settings):
    calls = []
    res = pass2.run(_raster(), _settings(fast_settings, max_tiles_per_pass=2), decode=lambda img: calls.append(img.shape) or [])
    assert res.capped and len(calls) <= 2 * 2          # 2 tiles x (1.0, upscale)

def test_derived_pixel_budget_stops_the_pass_quietly(fast_settings):
    calls = []
    res = pass2.run(_raster(), _settings(fast_settings, max_derived_pixels_per_page=1), decode=lambda img: calls.append(1) or [])
    assert res.capped and calls == [] and res.candidates == ()

def test_uncapped_run_is_not_flagged(fast_settings):
    assert pass2.run(_raster(300), _settings(fast_settings), decode=lambda img: []).capped is False
```
- Step 2 (RED): `python -m pytest tests/test_pass2_caps.py -q` -> `assert False` on `res.capped` (cap not implemented).
- Step 3 rewrite `pass2.run` to the final form:
```python
def run(raster, settings, decode=decode_image) -> PassResult:
    lim = settings.limits
    budget, capped, out = PixelBudget(lim), False, []
    gray = raster.pixels
    h, w = gray.shape
    tiles = tile_grid(w, h, settings.tile_size_px, settings.tile_overlap_px)
    if len(tiles) > lim.max_tiles_per_pass:
        tiles, capped = tiles[: lim.max_tiles_per_pass], True
    try:
        for i, t in enumerate(tiles):
            crop = np.ascontiguousarray(gray[t.y0:t.y1, t.x0:t.x1])
            for scale in (1.0, settings.upscale_factor):
                img = crop if scale == 1.0 else cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
                budget.spend(img.size)
                for d in decode(img):
                    out.append(_cand(d, f"p2:t{i}:s{scale}", tile_polygon_to_base(d.polygon, t, scale)))
        if settings.invert_pass:
            budget.spend(gray.size)
            for d in decode(255 - gray):
                out.append(_cand(d, "p2:inv", d.polygon))
    except BudgetExceeded:
        capped = True
    return PassResult(tuple(out), capped)
```
(imports `BudgetExceeded`, `PixelBudget` from `core.limits`).
- Step 4 (GREEN): passes along with `tests/test_pass2_*.py`.
- Step 5: checkpoint (`feat(core): pass 2 work caps`).

### M2-T12 Shape, contrast and edge-mark rules

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/core/rules.py`; Modify `src/barcode_detector/core/settings.py`; Create `tests/test_rules.py`.
**AC:** `is_edge_mark` flags ticks and dots near the page edge but not an 18 pt square at the margin; `passes_shape` rejects regions that are too small, too large, too elongated, too faint or too empty or full. **Covers:** AD-4, AD-5, FR-5, OQ-6.

- Step 1 `tests/test_rules.py`:
```python
import pytest
from barcode_detector.core.geometry import PageFrame
from barcode_detector.core.rules import is_edge_mark, passes_shape
from barcode_detector.core.settings import Settings

pytestmark = pytest.mark.req("AD-4", "AD-5", "FR-5")
S, F = Settings(), PageFrame.from_box((0, 0, 522, 1008), 0)

@pytest.mark.parametrize("bbox,expected", [
    ((2, 40, 5, 62), True),            # thin tick on the left edge
    ((3, 3, 9, 9), True),              # corner dot
    ((10, 400, 28, 418), False),       # 18 x 18 pt code in the left margin must survive
    ((250, 500, 252, 520), False),     # thin line mid-page is not an edge mark (other rules handle it)
])
def test_edge_marks(bbox, expected):
    assert is_edge_mark(bbox, F, S) is expected

@pytest.mark.parametrize("w,h,contrast,fill,expected", [
    (18, 18, 200, 0.5, True), (6, 40, 200, 0.5, False), (200, 200, 200, 0.5, False), (60, 8, 200, 0.5, False),
    (18, 18, 30, 0.5, False), (18, 18, 200, 0.05, False), (18, 18, 200, 0.95, False), (60, 20, 200, 0.5, True),
])
def test_shape_rules(w, h, contrast, fill, expected):
    assert passes_shape(w, h, contrast, fill, S) is expected
```
- Step 2 (RED): `python -m pytest tests/test_rules.py -q` -> `ModuleNotFoundError: barcode_detector.core.rules`.
- Step 3 `core/rules.py`:
```python
"""Config-driven rules that keep undecoded regions from flooding precision (AD-4, AD-5). Decoded codes are never filtered."""


def is_edge_mark(bbox_pt, frame, s) -> bool:
    x0, y0, x1, y1 = bbox_pt
    w, h = x1 - x0, y1 - y0
    near = (x0 <= s.edge_margin_pt or y0 <= s.edge_margin_pt
            or frame.width_pt - x1 <= s.edge_margin_pt or frame.height_pt - y1 <= s.edge_margin_pt)
    return near and (max(w, h) <= s.edge_mark_max_len_pt or min(w, h) <= s.edge_mark_thin_pt)


def passes_shape(w_pt, h_pt, contrast, fill, s) -> bool:
    lo, hi = min(w_pt, h_pt), max(w_pt, h_pt)
    return (lo >= s.undecoded_min_side_pt and hi <= s.undecoded_max_side_pt and hi / lo <= s.undecoded_max_aspect
            and contrast >= s.undecoded_min_contrast and s.undecoded_fill_min <= fill <= s.undecoded_fill_max)
```
add to `Settings` the fields `edge_margin_pt: float = 24.0`, `edge_mark_thin_pt: float = 3.0`, `edge_mark_max_len_pt: float = 8.0`, `undecoded_min_side_pt: float = 10.0`, `undecoded_max_side_pt: float = 150.0`, `undecoded_max_aspect: float = 4.0`, `undecoded_min_contrast: int = 100`, `undecoded_fill_min: float = 0.2`, `undecoded_fill_max: float = 0.85`.
- Step 4 (GREEN): passes. Record in the checkpoint that these defaults are conservative and only the operator tunes them on real data (OQ-6).
- Step 5: checkpoint (`feat(core): shape and edge-mark rules`).

### M2-T13 Pass 3: OpenCV region proposals

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/core/passes/pass3.py`; Modify `src/barcode_detector/core/settings.py`; Create `tests/test_pass3_regions.py`.
**AC:** `propose_regions` returns a region whose pixel bounding box has IoU >= 0.7 with a drawn code, capped at `max_candidates_per_pass`, largest first. **Covers:** FR-5, AD-4.

- Step 1 `tests/test_pass3_regions.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.geometry import iou_bbox
from barcode_detector.core.limits import Limits
from barcode_detector.core.passes.pass3 import propose_regions
from support.pdfgen import PdfBuilder, draw_code
from support.rasters import render_first_page

pytestmark = pytest.mark.req("FR-5", "AD-4")
BBOX = (60.0, 60.0, 120.0, 120.0)

def _raster():
    b = PdfBuilder(); p = b.add_page(width=240, height=240)
    draw_code(p, "datamatrix", "P3-REGION", BBOX)
    return render_first_page(b.build())

def test_region_covers_the_drawn_code(fast_settings):
    r = _raster()
    k = r.dpi / 72
    regions = propose_regions(r.pixels, k, fast_settings)
    want = tuple(v * k for v in BBOX)
    assert any(iou_bbox(reg.bbox, want) >= 0.7 for reg in regions)

def test_candidate_cap_and_order(fast_settings):
    r = _raster()
    capped = propose_regions(r.pixels, r.dpi / 72, dataclasses.replace(fast_settings, limits=Limits(max_candidates_per_pass=1)))
    assert len(capped) == 1
    allr = propose_regions(r.pixels, r.dpi / 72, fast_settings)
    areas = [(x.bbox[2] - x.bbox[0]) * (x.bbox[3] - x.bbox[1]) for x in allr]
    assert areas == sorted(areas, reverse=True)
```
- Step 2 (RED): `python -m pytest tests/test_pass3_regions.py -q` -> `ModuleNotFoundError: ...pass3`.
- Step 3 `core/passes/pass3.py`:
```python
from dataclasses import dataclass

import cv2
import numpy as np

from barcode_detector.core.geometry import Px, order_polygon


@dataclass(frozen=True)
class Region:
    polygon: tuple            # 4 Px, canonical order
    bbox: tuple               # (x0, y0, x1, y1) base pixels


def propose_regions(gray: np.ndarray, px_per_pt: float, s) -> list:
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    _, bw = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    k = max(3, int(round(s.pass3_close_pt * px_per_pt)) | 1)
    closed = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for c in contours:
        if cv2.contourArea(c) < 16:
            continue
        box = cv2.boxPoints(cv2.minAreaRect(c))
        poly = order_polygon(tuple(Px(float(x), float(y)) for x, y in box))
        xs, ys = [p.x for p in poly], [p.y for p in poly]
        out.append(Region(poly, (min(xs), min(ys), max(xs), max(ys))))
    out.sort(key=lambda r: (-(r.bbox[2] - r.bbox[0]) * (r.bbox[3] - r.bbox[1]), r.bbox[1], r.bbox[0]))
    return out[: s.limits.max_candidates_per_pass]
```
add to `Settings`: `pass3_close_pt: float = 1.5`, `pass3_pad_pt: float = 3.0`, `pass3_scale: float = 3.0`, `pass3_covered_overlap: float = 0.5`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): pass 3 region proposals`).

### M2-T14 Pass 3: drop regions already covered by earlier passes

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/passes/pass3.py`; Create `tests/test_pass3_coverage.py`.
**AC:** A region is dropped when at least `pass3_covered_overlap` of its box lies inside any covered box; a partially overlapping or disjoint region is kept. **Covers:** AD-4.

- Step 1 `tests/test_pass3_coverage.py`:
```python
import pytest
from barcode_detector.core.geometry import Px
from barcode_detector.core.passes.pass3 import Region, drop_covered

pytestmark = pytest.mark.req("AD-4")

def reg(x0, y0, x1, y1):
    return Region((Px(x0, y0), Px(x1, y0), Px(x1, y1), Px(x0, y1)), (x0, y0, x1, y1))

def test_coverage_rules():
    covered = [(0, 0, 100, 100)]
    keep = drop_covered([reg(10, 10, 90, 90), reg(80, 0, 180, 100), reg(300, 300, 400, 400)], covered, 0.5)
    assert [r.bbox for r in keep] == [(80, 0, 180, 100), (300, 300, 400, 400)]     # 20% overlapped: kept

def test_no_covered_boxes_keeps_everything():
    assert len(drop_covered([reg(0, 0, 5, 5)], [], 0.5)) == 1
```
- Step 2 (RED): `python -m pytest tests/test_pass3_coverage.py -q` -> `ImportError: cannot import name 'drop_covered'`.
- Step 3 append to `pass3.py`:
```python
def _inside_fraction(box, other) -> float:
    ix = max(0.0, min(box[2], other[2]) - max(box[0], other[0]))
    iy = max(0.0, min(box[3], other[3]) - max(box[1], other[1]))
    area = (box[2] - box[0]) * (box[3] - box[1])
    return (ix * iy) / area if area > 0 else 0.0


def drop_covered(regions, covered_boxes, min_overlap: float) -> list:
    return [r for r in regions if not any(_inside_fraction(r.bbox, c) >= min_overlap for c in covered_boxes)]
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): pass 3 coverage filter`).

### M2-T15 Pass 3: re-decode a region at higher scale

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/passes/pass3.py`; Create `tests/test_pass3_redecode.py`.
**AC:** `redecode` crops the region with padding, upscales it by `pass3_scale`, decodes, and maps the polygon back to base pixels; it returns `None` when nothing decodes. **Covers:** AD-3, AD-4.

- Step 1 `tests/test_pass3_redecode.py`:
```python
import dataclasses
import numpy as np, pytest
from barcode_detector.core.geometry import Px
from barcode_detector.core.models import Symbology
from barcode_detector.core.passes.decode import Decoded
from barcode_detector.core.passes.pass3 import Region, redecode
from barcode_detector.core.sensitive import Sensitive

pytestmark = pytest.mark.req("AD-3", "AD-4")

def test_polygon_maps_back_through_pad_and_scale(fast_settings):
    s = dataclasses.replace(fast_settings, pass3_pad_pt=3.0, pass3_scale=3.0)
    gray = np.full((400, 400), 255, np.uint8)
    region = Region((Px(100, 100), Px(200, 100), Px(200, 200), Px(100, 200)), (100, 100, 200, 200))
    seen = {}
    def fake(img):
        seen["shape"] = img.shape
        return [Decoded(Symbology.DATAMATRIX, (Px(30, 30), Px(90, 30), Px(90, 90), Px(30, 90)), b"R")]
    c = redecode(gray, region, 1.0, s, fake)             # 1 px per pt: pad = 3 px, crop = 97..203
    assert seen["shape"] == (318, 318)                    # (203 - 97) * 3
    assert c.polygon_px[0] == Px(97 + 10, 97 + 10) and c.provenance == "p3" and c.text == Sensitive(b"R")

def test_nothing_decoded_returns_none(fast_settings):
    gray = np.full((100, 100), 255, np.uint8)
    region = Region((Px(10, 10), Px(50, 10), Px(50, 50), Px(10, 50)), (10, 10, 50, 50))
    assert redecode(gray, region, 1.0, fast_settings, lambda img: []) is None
```
- Step 2 (RED): `python -m pytest tests/test_pass3_redecode.py -q` -> `ImportError: cannot import name 'redecode'`.
- Step 3 append to `pass3.py` (add `import math`, `from barcode_detector.core.passes.decode import decode_image`, `from barcode_detector.core.passes.types import RawCandidate`, `from barcode_detector.core.sensitive import Sensitive`):
```python
def redecode(gray, region, px_per_pt, s, decode=decode_image):
    pad = int(round(s.pass3_pad_pt * px_per_pt))
    h, w = gray.shape
    x0, y0 = max(0, int(region.bbox[0]) - pad), max(0, int(region.bbox[1]) - pad)
    x1, y1 = min(w, math.ceil(region.bbox[2]) + pad), min(h, math.ceil(region.bbox[3]) + pad)
    crop = np.ascontiguousarray(gray[y0:y1, x0:x1])
    up = cv2.resize(crop, None, fx=s.pass3_scale, fy=s.pass3_scale, interpolation=cv2.INTER_CUBIC)
    for d in decode(up):
        poly = tuple(Px(p.x / s.pass3_scale + x0, p.y / s.pass3_scale + y0) for p in d.polygon)
        return RawCandidate(d.symbology, order_polygon(poly), Sensitive(d.data) if d.data is not None else None, "p3")
    return None
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): pass 3 re-decode`).

### M2-T16 Pass 3: emit undecoded regions only when the rules pass

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/passes/pass3.py`; Create `tests/test_pass3_undecoded.py`.
**AC:** A deliberately damaged synthetic DataMatrix yields exactly one `decoded=false` candidate (symbology `unknown`) located on it; a page with edge ticks, a corner mark, a paragraph and short words yields none; regions already covered by earlier results are not re-emitted. **Covers:** FR-5, AD-4, SM-2 (F-17).

- Step 1 `tests/test_pass3_undecoded.py`:
```python
import pytest
from barcode_detector.core.geometry import Pt, bbox_of, iou_bbox, px_to_pt
from barcode_detector.core.models import Symbology
from barcode_detector.core.passes import pass3
from support.pdfgen import PdfBuilder, draw_code
from support.rasters import render_first_page

pytestmark = pytest.mark.req("FR-5", "AD-4", "SM-2")

def test_damaged_code_is_located_but_undecoded(fast_settings):
    b = PdfBuilder(); p = b.add_page(width=240, height=240)
    draw_code(p, "datamatrix", "P3-DAMAGED", (60, 60, 120, 120))
    p.fill_rect(60, 60, 75, 120, gray=1.0)              # erase the solid left column: the finder pattern is gone
    r = render_first_page(b.build())
    res = pass3.run(r, [], fast_settings)
    und = [c for c in res.candidates if not c.decoded]
    assert len(und) == 1 and und[0].symbology is Symbology.UNKNOWN and und[0].provenance == "p3"
    poly = tuple(px_to_pt(r.frame, r.size, q) for q in und[0].polygon_px)
    assert iou_bbox(bbox_of(poly), (60, 60, 120, 120)) >= 0.5

def test_marks_and_text_do_not_produce_undecoded_regions(fast_settings):
    b = PdfBuilder(); p = b.add_page(width=240, height=240)
    p.fill_rect(2, 40, 5, 62); p.fill_rect(3, 3, 9, 9)                         # edge tick, corner mark
    for i in range(6):
        p.add_text("The quick brown fox jumps over the lazy dog again", 20, 110 + i * 14, size=9)
    p.add_text("ABCD1234", 20, 200, size=9)
    res = pass3.run(render_first_page(b.build()), [], fast_settings)
    assert [c for c in res.candidates if not c.decoded] == []

def test_covered_regions_are_not_re_emitted(fast_settings):
    b = PdfBuilder(); p = b.add_page(width=240, height=240)
    draw_code(p, "datamatrix", "P3-DAMAGED", (60, 60, 120, 120)); p.fill_rect(60, 60, 75, 120, gray=1.0)
    r = render_first_page(b.build())
    k = r.dpi / 72
    assert pass3.run(r, [(50 * k, 50 * k, 130 * k, 130 * k)], fast_settings).candidates == ()
```
- Step 2 (RED): `python -m pytest tests/test_pass3_undecoded.py -q` -> `AttributeError: module ... has no attribute 'run'`.
- Step 3 append to `pass3.py` (imports: `PassResult` from types, `px_to_pt`, `Symbology`, `is_edge_mark`, `passes_shape`):
```python
def run(raster, covered_boxes_px, s, decode=decode_image) -> PassResult:
    """Pass 3: OpenCV candidates not covered by earlier results, re-decoded; failures kept as undecoded only if rules pass."""
    gray, k = raster.pixels, raster.dpi / 72.0
    regions = drop_covered(propose_regions(gray, k, s), covered_boxes_px, s.pass3_covered_overlap)
    out = []
    for reg in regions:
        cand = redecode(gray, reg, k, s, decode)
        if cand is not None:
            out.append(cand)
            continue
        x0, y0, x1, y1 = (int(reg.bbox[0]), int(reg.bbox[1]), math.ceil(reg.bbox[2]), math.ceil(reg.bbox[3]))
        crop = gray[y0:y1, x0:x1]
        if crop.size == 0:
            continue
        contrast = int(np.percentile(crop, 95) - np.percentile(crop, 5))
        fill = float((crop < 128).mean())
        tl = px_to_pt(raster.frame, raster.size, Px(reg.bbox[0], reg.bbox[1]))
        br = px_to_pt(raster.frame, raster.size, Px(reg.bbox[2], reg.bbox[3]))
        w_pt, h_pt = br.x - tl.x, br.y - tl.y
        if w_pt <= 0 or h_pt <= 0 or is_edge_mark((tl.x, tl.y, br.x, br.y), raster.frame, s):
            continue
        if not passes_shape(w_pt, h_pt, contrast, fill, s):
            continue
        out.append(RawCandidate(Symbology.UNKNOWN, reg.polygon, None, "p3", quality=min(1.0, contrast / 255.0)))
    return PassResult(tuple(out))
```
Thresholds are starting values: adjust `settings.py` defaults only within this task and only against these synthetic fixtures; record the final values in the checkpoint message.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): pass 3 undecoded emission`).

### M2-T17 Thread pinning and repeatable pass output

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/core/threads.py`, `tests/test_threads_and_determinism.py`.
**AC:** `pin_env` sets the BLAS/OpenMP thread variables to 1, `pin_cv2` makes OpenCV report one thread, and running passes 1 to 3 twice on one raster gives equal candidate lists. **Covers:** AD-6, SM-4.

- Step 1 `tests/test_threads_and_determinism.py`:
```python
import cv2, pytest
from barcode_detector.core.passes import pass1, pass2, pass3
from barcode_detector.core.threads import pin_cv2, pin_env
from support.pdfgen import PdfBuilder, draw_code
from support.rasters import render_first_page

pytestmark = pytest.mark.req("AD-6")

def test_env_and_cv2_are_pinned_to_one_thread():
    env = {}
    pin_env(env)
    assert env == {k: "1" for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")}
    pin_cv2()
    assert cv2.getNumThreads() == 1

def test_passes_are_repeatable(fast_settings):
    b = PdfBuilder(); p = b.add_page(width=240, height=240)
    draw_code(p, "qr", "DET-1", (30, 30, 110, 110)); draw_code(p, "datamatrix", "DET-2", (130, 130, 190, 190))
    r = render_first_page(b.build(), dpi=200)
    def everything():
        pin_cv2()
        a = pass1.run(r, fast_settings).candidates
        c = pass2.run(r, fast_settings).candidates
        return a, c, pass3.run(r, [], fast_settings).candidates
    assert everything() == everything()
```
- Step 2 (RED): `python -m pytest tests/test_threads_and_determinism.py -q` -> `ModuleNotFoundError: ...threads`.
- Step 3 `core/threads.py`:
```python
import os

THREAD_VARS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")


def pin_env(env=None) -> None:
    """Call before numpy is imported (the worker does); setdefault would hide a wrong inherited value, so overwrite."""
    env = os.environ if env is None else env
    for k in THREAD_VARS:
        env[k] = "1"


def pin_cv2() -> None:
    import cv2
    cv2.setNumThreads(1)
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): thread pinning and determinism`).
