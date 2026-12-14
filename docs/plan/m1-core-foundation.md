# M1 — Core foundation

**Part of:** `docs/plan/plan-index.md`. **Depends on:** M0 exit gate (DR-001 to DR-013 accepted). **Blocks:** M2 onward.

**Goal.** Create the repository scaffold, hash-locked dependencies and the shared core modules every later milestone imports: sensitive text, error codes, geometry, models, limits, settings, telemetry, plus the synthetic PDF generator and the shared test fixtures. Shared modules are built first (DRY); nothing here performs detection.

**Exit criteria.** `python -m pytest tests -q` is green; geometry round-trip (A1) holds on rotated and cropped frames; the synthetic generator produces decodable codes at known positions with rotation, crop box, raster and text variants; no free-form output exists outside `core.telemetry`.

**Execution notes.** Substitute exact versions from `docs/decisions/DR-004-tools-and-pins.md` where a task says `X.Y.Z`. The zxing-cpp writer call in `tests/support/modules.py` follows the API recorded in DR-005/DR-006; adjust only that one function if the recorded API differs. All test PDFs are generated in memory; nothing is written to disk.

---

### M1-T01 Repository scaffold and pytest configuration

**Required skills/MCPs:** provana-tdd.
**Files:** Create `pyproject.toml`, `src/barcode_detector/__init__.py`, `tests/support/__init__.py`, `tests/test_scaffold.py`.
**AC:** The project declares Python `>=3.12,<3.13`, every dependency is an exact `==` pin, the package imports, and the markers `req`, `real_data`, `windows_only`, `linux_only` are registered with `--strict-markers`. **Covers:** CON-2, AD-15.

- Step 1 `tests/test_scaffold.py`:
```python
import pathlib, re, tomllib
import pytest

pytestmark = pytest.mark.req("CON-2", "AD-15")
ROOT = pathlib.Path(__file__).resolve().parents[1]

def _project():
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]

def test_python_range():
    assert _project()["requires-python"] == ">=3.12,<3.13"

def test_every_dependency_is_an_exact_pin():
    deps = _project()["dependencies"] + sum(_project().get("optional-dependencies", {}).values(), [])
    assert deps and all(re.fullmatch(r"[A-Za-z0-9_.\-]+==[0-9][A-Za-z0-9.\-+]*", d) for d in deps)

def test_package_importable():
    import barcode_detector
    assert barcode_detector.__version__ == "0.1.0"

def test_markers_registered(pytestconfig):
    names = {m.split(":")[0].split("(")[0].strip() for m in pytestconfig.getini("markers")}
    assert {"req", "real_data", "windows_only", "linux_only"} <= names
```
- Step 2 (RED): `python -m pytest tests/test_scaffold.py -q` -> `FileNotFoundError: ... pyproject.toml`.
- Step 3 `pyproject.toml` (pins from DR-004; the three architecture pins are fixed):
```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "barcode-detector"
version = "0.1.0"
description = "Barcode locator: detection core, Azure Function adapter, local validation UI server, benchmark."
requires-python = ">=3.12,<3.13"
dependencies = [
    "pypdfium2==5.15.2",
    "zxing-cpp==3.2.0.post1",
    "opencv-python-headless==5.1.0.95",
    "numpy==X.Y.Z",
    "jsonschema==X.Y.Z",
]

[project.optional-dependencies]
azure = ["azure-functions==X.Y.Z"]
test = ["pytest==X.Y.Z"]

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src", "tests"]
addopts = "-ra --strict-markers -p pytester"
markers = [
    "req(*ids): requirement ids (FR-/CON-/AD-) this test evidences; feeds the evidence table",
    "real_data: needs operator-local Sample data (BD_SAMPLE_DIR); skipped when absent, skip count reported",
    "windows_only: runs only on Windows",
    "linux_only: runs only on Linux",
]
```
`src/barcode_detector/__init__.py`: `__version__ = "0.1.0"`. Empty `tests/support/__init__.py`. Create the venv and install: `python -m pip install -e ".[azure,test]"`.
- Step 4 (GREEN): `python -m pytest tests/test_scaffold.py -q` passes.
- Step 5: checkpoint (`chore: scaffold project`).

### M1-T02 Hash-locked requirements

**Required skills/MCPs:** provana-tdd; lock tool chosen in DR-004 (pip-tools assumed below).
**Files:** Create `requirements.lock`, `tests/test_lock.py`.
**AC:** `requirements.lock` pins every package with `==` and at least one `--hash=sha256:`, and contains every `pyproject.toml` pin at the same version. **Covers:** AD-6, AD-15.

- Step 1 `tests/test_lock.py`:
```python
import pathlib, re, tomllib
import pytest

pytestmark = pytest.mark.req("AD-6", "AD-15")
ROOT = pathlib.Path(__file__).resolve().parents[1]

def _entries():
    text = (ROOT / "requirements.lock").read_text(encoding="utf-8").replace("\\\n", " ")
    return [l.strip() for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]

def test_every_entry_is_pinned_and_hashed():
    entries = _entries()
    assert entries
    for e in entries:
        assert re.match(r"^[A-Za-z0-9_.\-]+==\S+", e), e[:40]
        assert "--hash=sha256:" in e, e[:40]

def test_pyproject_pins_are_in_the_lock():
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    pins = meta["dependencies"] + sum(meta["optional-dependencies"].values(), [])
    locked = {e.split()[0].lower().replace("_", "-") for e in _entries()}
    for p in pins:
        name, _, ver = p.partition("==")
        assert f"{name.lower().replace('_', '-')}=={ver}" in locked, p
```
- Step 2 (RED): `python -m pytest tests/test_lock.py -q` -> `FileNotFoundError: requirements.lock`.
- Step 3: `python -m piptools compile --generate-hashes --extra azure --extra test -o requirements.lock pyproject.toml`.
- Step 4 (GREEN): passes. Verify installability: `python -m pip install --require-hashes --dry-run -r requirements.lock` (on Linux the same file must resolve; record in M8-T09).
- Step 5: checkpoint (`chore: hash-locked requirements`).

### M1-T03 `Sensitive` wrapper

**Required skills/MCPs:** provana-tdd; [PII] (decoded text must never leak through repr, str, format or pickling errors).
**Files:** Create `src/barcode_detector/core/__init__.py` (empty for now), `src/barcode_detector/core/sensitive.py`, `tests/test_sensitive.py`.
**AC:** `Sensitive` holds bytes; `repr`, `str`, `format` and `%` never show the value; it is immutable, unhashable, picklable and compares by value only against another `Sensitive`. **Covers:** FR-9, AD-10.

- Step 1 `tests/test_sensitive.py`:
```python
import pickle
import pytest
from barcode_detector.core.sensitive import Sensitive

pytestmark = pytest.mark.req("FR-9", "AD-10")

def test_value_never_appears_in_text_forms():
    s = Sensitive(b"CANARY-abc123")
    for out in (repr(s), str(s), f"{s}", f"{s!r}", "%s" % s, "%r" % s, format(s, ">20")):
        assert "CANARY" not in out

def test_requires_bytes_and_error_has_no_value():
    with pytest.raises(TypeError) as e:
        Sensitive("CANARY-text")
    assert "CANARY" not in str(e.value)

def test_immutable_and_unhashable():
    s = Sensitive(b"x")
    with pytest.raises(AttributeError):
        s.other = 1
    with pytest.raises(TypeError):
        hash(s)

def test_equality_is_value_based_only_between_sensitives():
    assert Sensitive(b"a") == Sensitive(b"a")
    assert Sensitive(b"a") != Sensitive(b"b")
    assert Sensitive(b"a") != b"a"

def test_pickle_round_trip_keeps_value_and_redaction():
    s2 = pickle.loads(pickle.dumps(Sensitive(b"CANARY-z")))
    assert s2 == Sensitive(b"CANARY-z") and "CANARY" not in repr(s2)
```
- Step 2 (RED): `python -m pytest tests/test_sensitive.py -q` -> `ModuleNotFoundError: barcode_detector.core.sensitive`.
- Step 3 `src/barcode_detector/core/sensitive.py`:
```python
"""Decoded text lives here. Only core/serialise.py calls unwrap() (enforced by tests/test_sensitive_usage.py)."""


class Sensitive:
    __slots__ = ("_v",)

    def __init__(self, value: bytes):
        if not isinstance(value, (bytes, bytearray)):
            raise TypeError("Sensitive requires bytes")
        object.__setattr__(self, "_v", bytes(value))

    def __setattr__(self, name, value):
        raise AttributeError("Sensitive is immutable")

    def unwrap(self) -> bytes:
        return self._v

    def __repr__(self) -> str:
        return "Sensitive(<redacted>)"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return format("<redacted>", spec)

    def __eq__(self, other):
        return isinstance(other, Sensitive) and self._v == other._v

    __hash__ = None

    def __reduce__(self):
        return (Sensitive, (self._v,))
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): Sensitive wrapper`).

### M1-T04 Guard: `unwrap` only in the serialiser

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `tests/support/astscan.py`, `tests/test_sensitive_usage.py`.
**AC:** An AST scan fails when any `src` file other than `core/sensitive.py` and `core/serialise.py` references `.unwrap`. **Covers:** FR-6, FR-9, AD-10.

- Step 1 `tests/test_sensitive_usage.py`:
```python
import pathlib
import pytest
from support.astscan import find_attribute

pytestmark = pytest.mark.req("FR-6", "FR-9", "AD-10")
SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "barcode_detector"
ALLOWED = {"core/sensitive.py", "core/serialise.py"}

def test_scanner_detects_a_planted_violation(tmp_path):
    (tmp_path / "bad.py").write_text("def f(s):\n    return s.unwrap()\n")
    assert find_attribute(tmp_path, "unwrap") == [("bad.py", 2)]

def test_unwrap_is_used_only_by_the_serialiser():
    offenders = [(f, n) for f, n in find_attribute(SRC, "unwrap") if f not in ALLOWED]
    assert offenders == []
```
- Step 2 (RED): `python -m pytest tests/test_sensitive_usage.py -q` -> `ModuleNotFoundError: support.astscan`.
- Step 3 `tests/support/astscan.py`:
```python
import ast, pathlib


def _trees(root: pathlib.Path):
    for p in sorted(root.rglob("*.py")):
        yield p.relative_to(root).as_posix(), ast.parse(p.read_text(encoding="utf-8"))


def find_attribute(root, attr):
    return [(rel, n.lineno) for rel, t in _trees(pathlib.Path(root)) for n in ast.walk(t)
            if isinstance(n, ast.Attribute) and n.attr == attr]


def dotted(node) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr); node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def find_calls(root, predicate):
    return [(rel, n.lineno) for rel, t in _trees(pathlib.Path(root)) for n in ast.walk(t)
            if isinstance(n, ast.Call) and predicate(dotted(n.func))]


def find_imports(root):
    """[(relpath, lineno, imported module dotted name)] for every import statement."""
    out = []
    for rel, t in _trees(pathlib.Path(root)):
        for n in ast.walk(t):
            if isinstance(n, ast.Import):
                out += [(rel, n.lineno, a.name) for a in n.names]
            elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
                out += [(rel, n.lineno, n.module + "." + a.name) for a in n.names] + [(rel, n.lineno, n.module)]
    return out
```
- Step 4 (GREEN): passes (no `src` file uses `unwrap` yet).
- Step 5: checkpoint (`test: guard Sensitive.unwrap usage`).

### M1-T05 Stable error codes

**Required skills/MCPs:** provana-tdd; [PII] (exceptions carry a code, never text).
**Files:** Create `src/barcode_detector/core/errors.py`, `tests/test_errors.py`.
**AC:** `ErrorCode` enumerates exactly the codes of `response-contract.md`; `DetectorError` carries only a code and its string form is the code value. **Covers:** FR-8, AD-7, AD-10.

- Step 1 `tests/test_errors.py`:
```python
import pytest
from barcode_detector.core.errors import DetectorError, ErrorCode

pytestmark = pytest.mark.req("FR-8", "AD-7", "AD-10")
EXPECTED = {"bad_request", "unauthorized", "payload_too_large", "unsupported_media_type", "not_a_pdf", "invalid_pdf",
            "encrypted_pdf", "page_limit_exceeded", "internal_error",
            "page_timeout", "page_crashed", "page_memory_exceeded", "page_too_large", "page_failed"}

def test_codes_are_the_published_set():
    assert {c.value for c in ErrorCode} == EXPECTED

def test_error_carries_only_the_code():
    e = DetectorError(ErrorCode.INVALID_PDF)
    assert e.code is ErrorCode.INVALID_PDF and str(e) == "invalid_pdf"
    with pytest.raises(TypeError):
        DetectorError(ErrorCode.INVALID_PDF, "free text")
    with pytest.raises(TypeError):
        DetectorError("invalid_pdf")
```
- Step 2 (RED): `python -m pytest tests/test_errors.py -q` -> `ModuleNotFoundError`.
- Step 3 `src/barcode_detector/core/errors.py`:
```python
from enum import Enum


class ErrorCode(str, Enum):
    BAD_REQUEST = "bad_request"
    UNAUTHORIZED = "unauthorized"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"
    NOT_A_PDF = "not_a_pdf"
    INVALID_PDF = "invalid_pdf"
    ENCRYPTED_PDF = "encrypted_pdf"
    PAGE_LIMIT_EXCEEDED = "page_limit_exceeded"
    INTERNAL_ERROR = "internal_error"
    PAGE_TIMEOUT = "page_timeout"
    PAGE_CRASHED = "page_crashed"
    PAGE_MEMORY_EXCEEDED = "page_memory_exceeded"
    PAGE_TOO_LARGE = "page_too_large"
    PAGE_FAILED = "page_failed"


class DetectorError(Exception):
    """Carries a stable code only; no message, so no content can ride along."""

    def __init__(self, code: ErrorCode):
        if not isinstance(code, ErrorCode):
            raise TypeError("code must be an ErrorCode")
        super().__init__(code.value)
        self.code = code

    def __str__(self) -> str:
        return self.code.value
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): stable error codes`).

### M1-T06 Geometry: typed points, page frame, per-axis pixel scale

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/core/geometry.py`, `tests/test_geometry_frame.py`.
**AC:** `PageFrame.from_box` derives visible width and height from the box and `/Rotate`; `px_to_pt` scales each axis by `frame_pt / raster_px` using the actual raster size; `round_pt` rounds to 0.01 without negative zero. **Covers:** AD-2, FR-3.

- Step 1 `tests/test_geometry_frame.py`:
```python
import pytest
from barcode_detector.core.geometry import PageFrame, Pt, Px, px_to_pt, round_pt

pytestmark = pytest.mark.req("AD-2", "FR-3")

def test_frame_swaps_axes_for_quarter_turns():
    assert (PageFrame.from_box((0, 0, 200, 100), 0).width_pt, PageFrame.from_box((0, 0, 200, 100), 0).height_pt) == (200, 100)
    f = PageFrame.from_box((10, 20, 210, 120), 90)
    assert (f.width_pt, f.height_pt) == (100, 200)

def test_invalid_rotation_and_empty_box_rejected():
    with pytest.raises(ValueError):
        PageFrame.from_box((0, 0, 10, 10), 45)
    with pytest.raises(ValueError):
        PageFrame.from_box((5, 5, 5, 9), 0)

def test_px_to_pt_uses_actual_raster_size_per_axis():
    f = PageFrame.from_box((0, 0, 100.3, 200.1), 0)
    # 300 DPI -> 417.9 x 833.75 px, pdfium rounds up to 418 x 834: 72/DPI would be off by 0.07 pt
    p = px_to_pt(f, (418, 834), Px(418, 834))
    assert p == Pt(pytest.approx(100.3), pytest.approx(200.1))

def test_round_pt_has_two_decimals_and_no_negative_zero():
    assert round_pt(1.23456) == 1.23
    assert str(round_pt(-0.001)) == "0.0"
```
- Step 2 (RED): `python -m pytest tests/test_geometry_frame.py -q` -> `ModuleNotFoundError`.
- Step 3 `src/barcode_detector/core/geometry.py`:
```python
"""The only place coordinate spaces are converted (AD-2). Px: raster pixels, top-left origin. PdfUser: PDF user space,
bottom-left origin, unrotated. Pt: Page Points in the visible frame (after /Rotate and crop box), top-left origin."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Px:
    x: float
    y: float


@dataclass(frozen=True)
class PdfUser:
    x: float
    y: float


@dataclass(frozen=True)
class Pt:
    x: float
    y: float


@dataclass(frozen=True)
class PageFrame:
    width_pt: float
    height_pt: float
    rotation: int
    box: tuple  # (left, bottom, right, top) in PDF user space, unrotated

    @classmethod
    def from_box(cls, box, rotation: int = 0) -> "PageFrame":
        rot = rotation % 360
        if rot not in (0, 90, 180, 270):
            raise ValueError("rotation must be a multiple of 90")
        l, b, r, t = box
        w0, h0 = r - l, t - b
        if w0 <= 0 or h0 <= 0:
            raise ValueError("empty page box")
        swap = rot in (90, 270)
        return cls(h0 if swap else w0, w0 if swap else h0, rot, (l, b, r, t))


def px_to_pt(frame: PageFrame, raster_size: tuple, p: Px) -> Pt:
    w_px, h_px = raster_size
    return Pt(p.x * frame.width_pt / w_px, p.y * frame.height_pt / h_px)


def round_pt(v: float) -> float:
    return round(v, 2) + 0.0
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): geometry frame and pixel scale`).

### M1-T07 Geometry: PDF user space to Page Points for all four rotations

**Required skills/MCPs:** provana-tdd. Recipe verified by DR-008; amend if DR-008 differs.
**Files:** Modify `src/barcode_detector/core/geometry.py`; Create `tests/test_geometry_pdfuser.py`.
**AC:** `pdfuser_to_pt` maps the corners of a cropped page to the expected visible-frame corners for `/Rotate` 0, 90, 180 and 270. **Covers:** AD-2, FR-3, FR-7.

- Step 1 `tests/test_geometry_pdfuser.py`:
```python
import pytest
from barcode_detector.core.geometry import PageFrame, PdfUser, Pt, pdfuser_to_pt

pytestmark = pytest.mark.req("AD-2", "FR-3")
BOX = (10, 20, 210, 120)          # 200 x 100, non-zero origin
BL, TR = PdfUser(10, 20), PdfUser(210, 120)   # bottom-left and top-right of the unrotated box

@pytest.mark.parametrize("rot,bl,tr", [
    (0, Pt(0, 100), Pt(200, 0)),
    (90, Pt(0, 0), Pt(100, 200)),
    (180, Pt(200, 0), Pt(0, 100)),
    (270, Pt(100, 200), Pt(0, 0)),
])
def test_corners(rot, bl, tr):
    f = PageFrame.from_box(BOX, rot)
    assert pdfuser_to_pt(f, BL) == bl and pdfuser_to_pt(f, TR) == tr
```
- Step 2 (RED): `python -m pytest tests/test_geometry_pdfuser.py -q` -> `ImportError: cannot import name 'pdfuser_to_pt'`.
- Step 3 append to `geometry.py`:
```python
def pdfuser_to_pt(frame: PageFrame, p: PdfUser) -> Pt:
    l, b, r, t = frame.box
    u, v, w0, h0 = p.x - l, p.y - b, r - l, t - b
    rot = frame.rotation
    if rot == 0:
        return Pt(u, h0 - v)
    if rot == 90:
        return Pt(v, u)
    if rot == 180:
        return Pt(w0 - u, v)
    return Pt(h0 - v, w0 - u)          # 270
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): PDF user space to page points`).

### M1-T08 Geometry: inverses and the A1 round-trip limit

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/geometry.py`; Create `tests/test_geometry_roundtrip.py`.
**AC:** On rotated and cropped frames, `Pt -> PdfUser -> Pt` is exact and `Pt -> Px -> Pt` after 0.01 rounding changes an 18 x 18 pt box's IoU by less than 0.01. **Covers:** A1, AD-2.

- Step 1 `tests/test_geometry_roundtrip.py`:
```python
import math
import pytest
from barcode_detector.core.geometry import (PageFrame, PdfUser, Pt, Px, pdfuser_to_pt, pt_to_pdfuser, pt_to_px,
                                            px_to_pt, round_pt)

pytestmark = pytest.mark.req("AD-2")
BOXES = [(0, 0, 240, 240), (20, 30, 180, 170), (0, 0, 522, 1008)]
FRAMES = [PageFrame.from_box(b, r) for b in BOXES for r in (0, 90, 180, 270)]

def _iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)

@pytest.mark.parametrize("f", FRAMES)
def test_pt_pdfuser_round_trip_is_exact(f):
    for x, y in ((0, 0), (f.width_pt, f.height_pt), (17.25, 33.75)):
        q = pt_to_pdfuser(f, Pt(x, y))
        back = pdfuser_to_pt(f, q)
        assert math.isclose(back.x, x, abs_tol=1e-9) and math.isclose(back.y, y, abs_tol=1e-9)

@pytest.mark.parametrize("f", FRAMES)
def test_px_round_trip_and_iou_after_rounding(f):
    size = (math.ceil(f.width_pt * 300 / 72), math.ceil(f.height_pt * 300 / 72))
    box = (31.37, 40.11, 31.37 + 18, 40.11 + 18)
    px = [pt_to_px(f, size, Pt(box[0], box[1])), pt_to_px(f, size, Pt(box[2], box[3]))]
    back = [px_to_pt(f, size, p) for p in px]
    rounded = (round_pt(back[0].x), round_pt(back[0].y), round_pt(back[1].x), round_pt(back[1].y))
    assert all(abs(a - b) <= 0.005 + 1e-9 for a, b in zip(rounded, box))
    assert _iou(rounded, box) >= 0.99
```
- Step 2 (RED): `python -m pytest tests/test_geometry_roundtrip.py -q` -> `ImportError: cannot import name 'pt_to_pdfuser'`.
- Step 3 append to `geometry.py`:
```python
def pt_to_px(frame: PageFrame, raster_size: tuple, p: Pt) -> Px:
    w_px, h_px = raster_size
    return Px(p.x * w_px / frame.width_pt, p.y * h_px / frame.height_pt)


def pt_to_pdfuser(frame: PageFrame, p: Pt) -> PdfUser:
    l, b, r, t = frame.box
    w0, h0 = r - l, t - b
    rot = frame.rotation
    if rot == 0:
        u, v = p.x, h0 - p.y
    elif rot == 90:
        u, v = p.y, p.x
    elif rot == 180:
        u, v = w0 - p.x, p.y
    else:
        u, v = w0 - p.y, h0 - p.x          # 270
    return PdfUser(u + l, v + b)
```
- Step 4 (GREEN): passes. If the rounding assertion fails at 522x1008, report the numbers; do not loosen the 0.01 limit without owner approval (A1).
- Step 5: checkpoint (`feat(core): geometry inverses and round-trip bound`).

### M1-T09 Geometry: clamp with flag, canonical polygon order, bbox, IoU

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/geometry.py`; Create `tests/test_geometry_shapes.py`.
**AC:** `clamp_polygon` moves out-of-frame points to the frame edge and reports `moved`; `order_polygon` returns clockwise order starting at the smallest `(y, x)`; `bbox_of` and `iou_bbox` behave on known shapes. **Covers:** AD-2, FR-2, FR-3, FR-4 (support).

- Step 1 `tests/test_geometry_shapes.py`:
```python
import pytest
from barcode_detector.core.geometry import PageFrame, Pt, bbox_of, clamp_polygon, iou_bbox, order_polygon

pytestmark = pytest.mark.req("AD-2", "FR-3")
F = PageFrame.from_box((0, 0, 100, 100), 0)

def test_clamp_flags_only_real_moves():
    inside = (Pt(1, 1), Pt(9, 1), Pt(9, 9), Pt(1, 9))
    assert clamp_polygon(F, inside).moved is False
    out = clamp_polygon(F, (Pt(-3, 1), Pt(9, 1), Pt(9, 105), Pt(1, 9)))
    assert out.moved is True and out.polygon[0] == Pt(0, 1) and out.polygon[2] == Pt(9, 100)

def test_float_noise_at_the_edge_is_not_a_move():
    assert clamp_polygon(F, (Pt(0, 0), Pt(100.0000001, 0), Pt(100, 100), Pt(0, 100))).moved is False

def test_order_is_clockwise_from_smallest_y_then_x():
    rect = [Pt(20, 20), Pt(10, 10), Pt(10, 20), Pt(20, 10)]
    assert order_polygon(rect) == (Pt(10, 10), Pt(20, 10), Pt(20, 20), Pt(10, 20))
    diamond = [Pt(10, 15), Pt(15, 20), Pt(20, 15), Pt(15, 10)]
    assert order_polygon(diamond)[0] == Pt(15, 10) and order_polygon(diamond)[1] == Pt(20, 15)

def test_bbox_and_iou():
    assert bbox_of((Pt(1, 2), Pt(5, 2), Pt(5, 9), Pt(1, 9))) == (1, 2, 5, 9)
    assert iou_bbox((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
    assert iou_bbox((0, 0, 10, 10), (20, 20, 30, 30)) == 0.0
    assert iou_bbox((0, 0, 10, 10), (5, 0, 15, 10)) == pytest.approx(1 / 3)
```
- Step 2 (RED): `python -m pytest tests/test_geometry_shapes.py -q` -> `ImportError: cannot import name 'clamp_polygon'`.
- Step 3 append to `geometry.py` (add `import math` at the top):
```python
EPS = 1e-6


@dataclass(frozen=True)
class Clamped:
    polygon: tuple
    moved: bool


def clamp_polygon(frame: PageFrame, polygon) -> Clamped:
    out, moved = [], False
    for p in polygon:
        x = min(max(p.x, 0.0), frame.width_pt)
        y = min(max(p.y, 0.0), frame.height_pt)
        moved = moved or abs(x - p.x) > EPS or abs(y - p.y) > EPS
        out.append(type(p)(x, y))
    return Clamped(tuple(out), moved)


def order_polygon(polygon) -> tuple:
    cx = sum(p.x for p in polygon) / 4
    cy = sum(p.y for p in polygon) / 4
    pts = sorted(polygon, key=lambda p: (math.atan2(p.y - cy, p.x - cx), p.y, p.x))
    start = min(range(4), key=lambda i: (round(pts[i].y, 2), round(pts[i].x, 2)))
    return tuple(pts[start:] + pts[:start])


def bbox_of(polygon) -> tuple:
    xs, ys = [p.x for p in polygon], [p.y for p in polygon]
    return (min(xs), min(ys), max(xs), max(ys))


def iou_bbox(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): polygon clamp, order, bbox, iou`).

### M1-T10 Result models

**Required skills/MCPs:** provana-tdd; [PII] (text field is `Sensitive`).
**Files:** Create `src/barcode_detector/core/models.py`, `tests/test_models.py`.
**AC:** `Symbology` equals the contract list; `Detection` enforces 4 points, a box enclosing the polygon, confidence in [0, 1] and text present exactly when decoded; an Other-type line has `type_value == "other"` and is never decoded; `PageResult` enforces status-dependent fields. **Covers:** FR-2, FR-6, FR-7, AD-5, AD-7.

- Step 1 `tests/test_models.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.errors import ErrorCode
from barcode_detector.core.geometry import Pt, Px
from barcode_detector.core.models import (Detection, OtherLines, PageResult, PageStatus, Symbology)
from barcode_detector.core.sensitive import Sensitive

pytestmark = pytest.mark.req("FR-2", "FR-6", "FR-7", "AD-5", "AD-7")
CONTRACT = {"qr", "microqr", "rmqr", "datamatrix", "aztec", "pdf417", "maxicode", "code128", "code39", "code93",
            "codabar", "itf", "ean8", "ean13", "upca", "upce", "databar", "databar_expanded", "databar_limited",
            "dxfilmedge", "unknown"}
POLY_PT = (Pt(0, 0), Pt(10, 0), Pt(10, 10), Pt(0, 10))
POLY_PX = (Px(0, 0), Px(40, 0), Px(40, 40), Px(0, 40))

def det(**kw):
    base = dict(symbology=Symbology.QR, polygon_pt=POLY_PT, bbox_pt=(0, 0, 10, 10), polygon_px=POLY_PX,
                bbox_px=(0, 0, 40, 40), decoded=True, confidence=0.9, text=Sensitive(b"x"))
    return Detection(**{**base, **kw})

def test_symbology_values_match_the_contract():
    assert {s.value for s in Symbology} == CONTRACT

def test_detection_is_frozen_and_validates():
    d = det()
    with pytest.raises(dataclasses.FrozenInstanceError):
        d.confidence = 0.1
    for bad in (dict(confidence=1.5), dict(decoded=False), dict(text=None),
                dict(bbox_pt=(2, 2, 8, 8)), dict(polygon_pt=POLY_PT[:3])):
        with pytest.raises(ValueError):
            det(**bad)

def test_other_line_is_typed_other_and_never_decoded():
    o = det(symbology=None, decoded=False, text=None)
    assert o.type_value == "other"
    with pytest.raises(ValueError):
        det(symbology=None)          # decoded=True is not allowed for other

def test_page_result_status_rules():
    ok = PageResult(page=1, status=PageStatus.OK, width_pt=10, height_pt=10, width_px=40, height_px=40,
                    other_lines=OtherLines.CHECKED)
    assert ok.detections == ()
    with pytest.raises(ValueError):
        PageResult(page=1, status=PageStatus.OK)                       # needs dimensions
    with pytest.raises(ValueError):
        PageResult(page=1, status=PageStatus.ERROR)                    # needs an error code
    assert PageResult(page=2, status=PageStatus.ERROR, error_code=ErrorCode.PAGE_TIMEOUT).detections == ()
    assert PageResult(page=3, status=PageStatus.NOT_PROCESSED).error_code is None
```
- Step 2 (RED): `python -m pytest tests/test_models.py -q` -> `ModuleNotFoundError`.
- Step 3 `src/barcode_detector/core/models.py`:
```python
from dataclasses import dataclass
from enum import Enum

from barcode_detector.core.errors import ErrorCode
from barcode_detector.core.geometry import Pt, Px
from barcode_detector.core.sensitive import Sensitive

SCHEMA_VERSION = "1.0"
OTHER_TYPE = "other"


class Symbology(str, Enum):
    QR = "qr"; MICROQR = "microqr"; RMQR = "rmqr"; DATAMATRIX = "datamatrix"; AZTEC = "aztec"
    PDF417 = "pdf417"; MAXICODE = "maxicode"; CODE128 = "code128"; CODE39 = "code39"; CODE93 = "code93"
    CODABAR = "codabar"; ITF = "itf"; EAN8 = "ean8"; EAN13 = "ean13"; UPCA = "upca"; UPCE = "upce"
    DATABAR = "databar"; DATABAR_EXPANDED = "databar_expanded"; DATABAR_LIMITED = "databar_limited"
    DXFILMEDGE = "dxfilmedge"; UNKNOWN = "unknown"      # unknown: provisional, OQ-9


class PageStatus(str, Enum):
    OK = "ok"; ERROR = "error"; NOT_PROCESSED = "not_processed"


class OtherLines(str, Enum):
    CHECKED = "checked"; NOT_AVAILABLE = "not_available"


@dataclass(frozen=True)
class Detection:
    symbology: Symbology | None          # None marks an Other-type line (separate path, AD-5)
    polygon_pt: tuple
    bbox_pt: tuple
    polygon_px: tuple
    bbox_px: tuple
    decoded: bool
    confidence: float
    text: Sensitive | None = None

    def __post_init__(self):
        if len(self.polygon_pt) != 4 or len(self.polygon_px) != 4:
            raise ValueError("a polygon has exactly 4 points")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence outside [0, 1]")
        if self.decoded != (self.text is not None):
            raise ValueError("text must be present exactly when decoded")
        if self.symbology is None and self.decoded:
            raise ValueError("other-type lines are never decoded")
        xs, ys = [p.x for p in self.polygon_pt], [p.y for p in self.polygon_pt]
        x0, y0, x1, y1 = self.bbox_pt
        if min(xs) < x0 - 1e-6 or max(xs) > x1 + 1e-6 or min(ys) < y0 - 1e-6 or max(ys) > y1 + 1e-6:
            raise ValueError("bbox must enclose the polygon")

    @property
    def type_value(self) -> str:
        return OTHER_TYPE if self.symbology is None else self.symbology.value


@dataclass(frozen=True)
class PageResult:
    page: int
    status: PageStatus
    width_pt: float | None = None
    height_pt: float | None = None
    width_px: int | None = None
    height_px: int | None = None
    other_lines: OtherLines | None = None
    detections: tuple = ()
    error_code: ErrorCode | None = None

    def __post_init__(self):
        if self.status is PageStatus.OK and None in (self.width_pt, self.height_pt, self.width_px,
                                                     self.height_px, self.other_lines):
            raise ValueError("an ok page needs dimensions and other_lines")
        if self.status is PageStatus.ERROR and self.error_code is None:
            raise ValueError("an error page needs an error code")
        if self.status is not PageStatus.OK and self.detections:
            raise ValueError("only ok pages carry detections")


@dataclass(frozen=True)
class DetectionResult:
    request_id: str
    config_hash: str
    render_dpi: int
    page_count: int
    pages: tuple
    schema_version: str = SCHEMA_VERSION

    @property
    def complete(self) -> bool:
        return all(p.status is PageStatus.OK for p in self.pages)
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): result models`).

### M1-T11 Limits module

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/core/envload.py`, `src/barcode_detector/core/limits.py`, `tests/test_limits.py`.
**AC:** `core.limits` defines every limit, checks them in the documented order, rejects bodies by declared or actual size, page counts over 20, rasters over the pixel cap, and exposes a derived-pixel budget. **Covers:** AD-8, FR-1, A6.

- Step 1 `tests/test_limits.py`:
```python
import pytest
from barcode_detector.core.errors import DetectorError, ErrorCode
from barcode_detector.core.limits import (BudgetExceeded, LIMIT_ORDER, Limits, PixelBudget, check_body_size,
                                          check_page_count, check_raster_pixels)

pytestmark = pytest.mark.req("AD-8", "FR-1")
L = Limits()

def code(fn, *a):
    with pytest.raises(DetectorError) as e:
        fn(*a)
    return e.value.code

def test_defaults_follow_the_prd():
    assert (L.max_body_bytes, L.max_pages, L.request_deadline_s) == (25 * 1024 * 1024, 20, 180.0)

def test_order_is_the_architecture_order():
    assert LIMIT_ORDER == ("body", "pages", "raster", "derived", "tiles", "candidates", "page_time", "request_deadline")

def test_body_checks_declared_and_actual_size():
    check_body_size(L, None, 10)
    check_body_size(L, L.max_body_bytes, L.max_body_bytes)
    assert code(check_body_size, L, L.max_body_bytes + 1, 10) is ErrorCode.PAYLOAD_TOO_LARGE
    assert code(check_body_size, L, 10, L.max_body_bytes + 1) is ErrorCode.PAYLOAD_TOO_LARGE

def test_page_count_and_raster_caps():
    check_page_count(L, 20)
    assert code(check_page_count, L, 21) is ErrorCode.PAGE_LIMIT_EXCEEDED
    check_raster_pixels(L, 4000, 10000)
    assert code(check_raster_pixels, L, 7000, 6000) is ErrorCode.PAGE_TOO_LARGE

def test_derived_budget_accumulates():
    b = PixelBudget(Limits(max_derived_pixels_per_page=100))
    b.spend(60)
    with pytest.raises(BudgetExceeded):
        b.spend(60)
```
- Step 2 (RED): `python -m pytest tests/test_limits.py -q` -> `ModuleNotFoundError`.
- Step 3 `src/barcode_detector/core/envload.py`:
```python
import os
from pathlib import Path


def convert(name: str, raw: str, default):
    try:
        if isinstance(default, bool):
            if raw.strip().lower() not in ("0", "1", "true", "false"):
                raise ValueError
            return raw.strip().lower() in ("1", "true")
        if isinstance(default, int):
            return int(raw)
        if isinstance(default, float):
            return float(raw)
        if default is None:
            return Path(raw)
        return raw
    except ValueError:
        raise ValueError(f"invalid value for {name}") from None          # the value itself is never echoed


def load_prefixed(cls, env, prefix: str, skip=(), ignore_prefixes=()):
    import dataclasses
    fields = {f.name: f for f in dataclasses.fields(cls) if f.name not in skip}
    defaults = {n: (f.default if f.default is not dataclasses.MISSING else None) for n, f in fields.items()}
    out, unknown = {}, []
    for key, raw in env.items():
        if not key.startswith(prefix) or any(key.startswith(p) for p in ignore_prefixes):
            continue
        name = key[len(prefix):].lower()
        if name in fields:
            out[name] = convert(key, raw, defaults[name])
        else:
            unknown.append(key)
    if unknown:
        raise ValueError(f"unknown settings: {sorted(unknown)}")           # names only, never values
    return out
```
`src/barcode_detector/core/limits.py`:
```python
"""The only place limits are defined or checked (AD-8)."""
from dataclasses import dataclass

from barcode_detector.core.envload import load_prefixed
from barcode_detector.core.errors import DetectorError, ErrorCode

LIMIT_ORDER = ("body", "pages", "raster", "derived", "tiles", "candidates", "page_time", "request_deadline")


class BudgetExceeded(Exception):
    """A work cap (derived pixels, tiles, candidates) was reached; the pass stops early, the page continues."""


@dataclass(frozen=True)
class Limits:
    max_body_bytes: int = 25 * 1024 * 1024
    max_pages: int = 20
    max_raster_pixels: int = 40_000_000
    max_derived_pixels_per_page: int = 400_000_000
    max_tiles_per_pass: int = 64
    max_candidates_per_pass: int = 200
    page_budget_s: float = 30.0
    request_deadline_s: float = 180.0

    @classmethod
    def from_env(cls, env, prefix: str = "BD_LIMIT_") -> "Limits":
        return cls(**load_prefixed(cls, env, prefix))

    def hashable(self) -> dict:
        """Result-affecting limits only; time budgets never change what is detected."""
        return {"max_raster_pixels": self.max_raster_pixels, "max_derived_pixels_per_page": self.max_derived_pixels_per_page,
                "max_tiles_per_pass": self.max_tiles_per_pass, "max_candidates_per_pass": self.max_candidates_per_pass}


def check_body_size(limits: Limits, declared, actual: int) -> None:
    if (declared is not None and declared > limits.max_body_bytes) or actual > limits.max_body_bytes:
        raise DetectorError(ErrorCode.PAYLOAD_TOO_LARGE)


def check_page_count(limits: Limits, n: int) -> None:
    if n > limits.max_pages:
        raise DetectorError(ErrorCode.PAGE_LIMIT_EXCEEDED)


def check_raster_pixels(limits: Limits, width_px: int, height_px: int) -> None:
    if width_px * height_px > limits.max_raster_pixels:
        raise DetectorError(ErrorCode.PAGE_TOO_LARGE)


class PixelBudget:
    def __init__(self, limits: Limits):
        self._left = limits.max_derived_pixels_per_page

    def spend(self, pixels: int) -> None:
        if pixels > self._left:
            raise BudgetExceeded()
        self._left -= pixels
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): limits module`).

### M1-T12 Frozen settings with config hash

**Required skills/MCPs:** provana-tdd; [PII] (error text must not echo values).
**Files:** Create `src/barcode_detector/core/settings.py`, `tests/test_settings.py`.
**AC:** `Settings` is frozen; `from_env` reads `BD_`-prefixed variables, rejects unknown names and bad values without echoing them; the config hash changes with detection-affecting fields only; no field is named like a secret. **Covers:** FR-11, AD-6, AD-11.

- Step 1 `tests/test_settings.py`:
```python
import dataclasses, re
import pytest
from barcode_detector.core.settings import Settings

pytestmark = pytest.mark.req("FR-11", "AD-6", "AD-11")

def test_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        Settings().render_dpi = 100

def test_from_env_reads_prefixed_values_and_nested_limits():
    s = Settings.from_env({"BD_RENDER_DPI": "400", "BD_DEV_ANONYMOUS": "1", "BD_LIMIT_MAX_PAGES": "5", "PATH": "x"})
    assert (s.render_dpi, s.dev_anonymous, s.limits.max_pages) == (400, True, 5)

def test_unknown_and_bad_values_fail_without_echoing_them():
    with pytest.raises(ValueError) as e:
        Settings.from_env({"BD_NOT_A_SETTING": "CANARY-secret"})
    assert "CANARY" not in str(e.value) and "BD_NOT_A_SETTING" in str(e.value)
    with pytest.raises(ValueError) as e:
        Settings.from_env({"BD_RENDER_DPI": "CANARY-abc"})
    assert "CANARY" not in str(e.value)

def test_hash_tracks_detection_fields_only():
    base = Settings().config_hash()
    assert re.fullmatch(r"[0-9a-f]{64}", base)
    assert dataclasses.replace(Settings(), render_dpi=400).config_hash() != base
    assert dataclasses.replace(Settings(), dev_anonymous=True, isolation="subprocess").config_hash() == base

def test_no_secret_shaped_field_names():
    names = [f.name for f in dataclasses.fields(Settings)]
    assert not [n for n in names if re.search(r"secret|password|token|key|connection", n)]
```
- Step 2 (RED): `python -m pytest tests/test_settings.py -q` -> `ModuleNotFoundError`.
- Step 3 `src/barcode_detector/core/settings.py`:
```python
import dataclasses, hashlib, json, os
from dataclasses import dataclass, field
from pathlib import Path

from barcode_detector.core.envload import load_prefixed
from barcode_detector.core.limits import Limits

ENV_PREFIX = "BD_"
HASH_EXCLUDE = frozenset({"isolation", "dev_anonymous", "bind_host", "ui_proxy_target", "sample_dir",
                          "ground_truth_dir", "manifest_path", "benchmark_out_dir", "limits"})


@dataclass(frozen=True)
class Settings:
    render_dpi: int = 300                        # provisional; final value from DR-007
    fusion_iou_threshold: float = 0.5
    text_layer_min_chars: int = 50
    isolation: str = "inprocess"                 # "inprocess" | "subprocess" (production default flips in M5-T04)
    dev_anonymous: bool = False
    bind_host: str = ""
    ui_proxy_target: str = "http://127.0.0.1:7071/api/detect"
    sample_dir: Path | None = None
    ground_truth_dir: Path | None = None
    manifest_path: Path | None = None
    benchmark_out_dir: Path | None = None
    limits: Limits = field(default_factory=Limits)

    @classmethod
    def from_env(cls, env=None) -> "Settings":
        env = os.environ if env is None else env
        flat = load_prefixed(cls, env, ENV_PREFIX, skip=("limits",), ignore_prefixes=("BD_LIMIT_",))
        return cls(**flat, limits=Limits.from_env(env))

    def config_hash(self) -> str:
        data = {f.name: getattr(self, f.name) for f in dataclasses.fields(self) if f.name not in HASH_EXCLUDE}
        data["limits"] = self.limits.hashable()
        return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode("utf-8")).hexdigest()
```
Later tasks that add a settings field add it here with its own test; fields that affect results are hashed automatically.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): frozen settings and config hash`).

### M1-T13 Telemetry allow-list

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `src/barcode_detector/core/telemetry.py`, `tests/test_telemetry.py`.
**AC:** `emit` accepts only typed records whose fields are ids, integers, floats, booleans or enums; a record with a string field or any non-record object raises `TypeError` without echoing the value; emitted lines are JSON with sorted keys. **Covers:** FR-9, AD-10, AD-18.

- Step 1 `tests/test_telemetry.py`:
```python
import dataclasses, json, logging
import pytest
from barcode_detector.core.models import PageStatus
from barcode_detector.core.telemetry import PageRecord, RequestId, RequestRecord, TelemetryRecord, emit, new_request_id

pytestmark = pytest.mark.req("FR-9", "AD-10", "AD-18")

def test_request_id_is_32_hex():
    assert len(new_request_id()) == 32
    with pytest.raises(ValueError):
        RequestId("not hex")

def test_emits_json_through_the_platform_logger(caplog):
    caplog.set_level(logging.INFO, logger="barcode_detector.telemetry")
    rid = new_request_id()
    emit(PageRecord(request_id=rid, page=1, status=PageStatus.OK, duration_ms=12, peak_mem_mb=300, detections=2, clamped=0))
    payload = json.loads(caplog.records[-1].getMessage())
    assert payload["event"] == "PageRecord" and payload["status"] == "ok" and payload["request_id"] == rid

def test_free_text_fields_are_rejected_without_echo():
    @dataclasses.dataclass(frozen=True)
    class Bad(TelemetryRecord):
        note: str
    with pytest.raises(TypeError) as e:
        emit(Bad(note="CANARY-leak"))
    assert "CANARY" not in str(e.value)
    with pytest.raises(TypeError):
        emit({"a": 1})
```
- Step 2 (RED): `python -m pytest tests/test_telemetry.py -q` -> `ModuleNotFoundError`.
- Step 3 `src/barcode_detector/core/telemetry.py`:
```python
"""The only runtime output channel (AD-10, AD-18): typed, content-free records written via the platform logger."""
import dataclasses, enum, json, logging, re, uuid
from dataclasses import dataclass

from barcode_detector.core.models import PageStatus

_LOG = logging.getLogger("barcode_detector.telemetry")
_ID = re.compile(r"^[0-9a-f]{32}$")


class RequestId(str):
    def __new__(cls, value):
        if not isinstance(value, str) or not _ID.fullmatch(value):
            raise ValueError("invalid request id")
        return super().__new__(cls, value)


def new_request_id() -> RequestId:
    return RequestId(uuid.uuid4().hex)


@dataclass(frozen=True)
class TelemetryRecord:
    pass


@dataclass(frozen=True)
class RequestRecord(TelemetryRecord):
    request_id: RequestId
    page_count: int
    duration_ms: int
    complete: bool


@dataclass(frozen=True)
class PageRecord(TelemetryRecord):
    request_id: RequestId
    page: int
    status: PageStatus
    duration_ms: int
    peak_mem_mb: int
    detections: int
    clamped: int


_ALLOWED = (bool, int, float, enum.Enum, RequestId)


def emit(record) -> None:
    if not isinstance(record, TelemetryRecord):
        raise TypeError("not a telemetry record")
    payload = {"event": type(record).__name__}
    for f in dataclasses.fields(record):
        v = getattr(record, f.name)
        if not isinstance(v, _ALLOWED):
            raise TypeError("telemetry field type not allowed")
        payload[f.name] = v.value if isinstance(v, enum.Enum) else (str(v) if isinstance(v, RequestId) else v)
    _LOG.info(json.dumps(payload, sort_keys=True))
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): telemetry allow-list`).

### M1-T14 Guard: no free-form output outside telemetry

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `tests/test_no_freeform_output.py`.
**AC:** An AST scan fails when `src` contains `print`, logger calls, `warnings.warn` or stdout/stderr writes outside `core/telemetry.py` and the two CLI entry files. **Covers:** FR-9, AD-10.

- Step 1 `tests/test_no_freeform_output.py`:
```python
import pathlib, re
import pytest
from support.astscan import find_calls

pytestmark = pytest.mark.req("FR-9", "AD-10")
SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "barcode_detector"
ALLOWED = {"core/telemetry.py", "benchmark/cli.py", "benchmark/manifest_cli.py", "adapters/ui_server/__main__.py"}   # CLIs print fixed, content-free lines
BANNED = re.compile(r"^(print|warnings\.warn|traceback\.print_\w+|sys\.(stdout|stderr)\.write|"
                    r"(logging|logger|log|_log|_LOG)\.(debug|info|warning|error|exception|critical|log|getLogger))$")

def test_scanner_flags_planted_calls(tmp_path):
    (tmp_path / "x.py").write_text("import logging\nprint('a')\nlogging.getLogger('x').info('b')\n")
    assert sorted(n for _, n in find_calls(tmp_path, BANNED.match)) == [2, 3]     # print, logging.getLogger
    (tmp_path / "y.py").write_text("logger.warning('z')\n")
    assert ("y.py", 1) in find_calls(tmp_path, BANNED.match)

def test_src_has_no_freeform_output():
    hits = [(f, n) for f, n in find_calls(SRC, BANNED.match) if f not in ALLOWED]
    assert hits == []
```
- Step 2 (RED): `python -m pytest tests/test_no_freeform_output.py -q` -> the planted-violation test fails if `dotted`/`BANNED` miss a case (for example a bare `print`). This is a guard task: if both tests pass at first run because T04's scanner already supports it, record "guard confirmed, no production code" and continue (index convention C-7).
- Step 3: adjust `find_calls`/`BANNED` until both tests pass. `core/telemetry.py` itself uses `_LOG.info` and stays allow-listed.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: forbid free-form output`).

### M1-T15 Synthetic PDF builder: pages open in pdfium, deterministic bytes

**Required skills/MCPs:** provana-tdd; [PII-NONE] (no real data).
**Files:** Create `tests/support/pdfgen.py`, `tests/test_pdfgen_basic.py`.
**AC:** `PdfBuilder` builds multi-page PDFs from the standard library only, byte-identical on repeat, that pdfium opens with the expected page count and size, with a drawn rectangle visible as ink. **Covers:** AD-17, OQ-11.

- Step 1 `tests/test_pdfgen_basic.py`:
```python
import numpy as np, pypdfium2 as pdfium, pytest
from support.pdfgen import PdfBuilder

pytestmark = pytest.mark.req("AD-17")

def _gray(page, scale=1.0):
    a = page.render(scale=scale, grayscale=True).to_numpy()
    return a[..., 0] if a.ndim == 3 else a

def test_two_pages_open_with_expected_size():
    b = PdfBuilder(); b.add_page(width=240, height=300); b.add_page(width=100, height=100)
    doc = pdfium.PdfDocument(b.build())
    assert len(doc) == 2 and doc[0].get_size() == (240, 300)

def test_output_is_deterministic():
    def make():
        b = PdfBuilder(); p = b.add_page(); p.ops.append(b"0 g 10 10 50 50 re f"); return b.build()
    assert make() == make()

def test_drawn_rectangle_is_ink():
    b = PdfBuilder(); p = b.add_page(width=100, height=100); p.ops.append(b"0 g 10 10 50 50 re f")
    arr = _gray(pdfium.PdfDocument(b.build())[0])
    assert (arr < 128).sum() > 1500 and arr[5, 5] > 200
```
- Step 2 (RED): `python -m pytest tests/test_pdfgen_basic.py -q` -> `ModuleNotFoundError: support.pdfgen`.
- Step 3 `tests/support/pdfgen.py` (promote `spikes/tinypdf.py` structure; standard library only):
```python
"""Synthetic PDF builder for tests. Standard library only. Bytes are deterministic: no dates, no random ids."""
from dataclasses import dataclass, field


@dataclass
class Page:
    width: float = 240.0
    height: float = 240.0
    ops: list = field(default_factory=list)       # content-stream fragments (bytes)


def _assemble(objs, trailer_extra: bytes = b"") -> bytes:
    out, offs = bytearray(b"%PDF-1.7\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R %s >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, trailer_extra, x)
    return bytes(out)


class PdfBuilder:
    def __init__(self):
        self.pages: list[Page] = []

    def add_page(self, **kw) -> Page:
        p = Page(**kw)
        self.pages.append(p)
        return p

    def build(self) -> bytes:
        objs = [b"", b""]
        kids = []
        for p in self.pages:
            content = b"\n".join(p.ops)
            objs.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
            c_no = len(objs)
            objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.3f %.3f] /Contents %d 0 R /Resources << >> >>"
                        % (p.width, p.height, c_no))
            kids.append(len(objs))
        objs[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        objs[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in kids), len(kids))
        return _assemble(objs)
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: synthetic PDF builder core`).

### M1-T16 Synthetic PDF builder: `/Rotate`, `/CropBox`, frame-space rectangles

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `tests/support/pdfgen.py`; Create `tests/test_pdfgen_frame.py`.
**AC:** A rectangle drawn at frame coordinates on pages with `/Rotate` 0/90/180/270 and an offset crop box renders as ink whose bounding box, converted with `px_to_pt`, matches the requested frame rectangle within 1 pt. **Covers:** FR-3, AD-2, AD-17.

- Step 1 `tests/test_pdfgen_frame.py`:
```python
import numpy as np, pypdfium2 as pdfium, pytest
from barcode_detector.core.geometry import Px, px_to_pt
from support.pdfgen import PdfBuilder

pytestmark = pytest.mark.req("FR-3", "AD-2", "AD-17")
RECT = (40.0, 60.0, 100.0, 90.0)

@pytest.mark.parametrize("rot", [0, 90, 180, 270])
@pytest.mark.parametrize("crop", [None, (20.0, 30.0, 180.0, 170.0)], ids=["nocrop", "crop"])
def test_frame_rectangle_lands_where_requested(rot, crop):
    b = PdfBuilder(); p = b.add_page(width=200, height=200, rotate=rot, cropbox=crop)
    p.fill_rect(*RECT)
    page = pdfium.PdfDocument(b.build())[0]
    a = page.render(scale=300 / 72, grayscale=True).to_numpy(); a = a[..., 0] if a.ndim == 3 else a
    ys, xs = np.where(a < 128)
    f = p.frame()
    size = (a.shape[1], a.shape[0])
    tl = px_to_pt(f, size, Px(xs.min(), ys.min())); br = px_to_pt(f, size, Px(xs.max() + 1, ys.max() + 1))
    assert all(abs(g - w) <= 1.0 for g, w in zip((tl.x, tl.y, br.x, br.y), RECT))
```
- Step 2 (RED): `python -m pytest tests/test_pdfgen_frame.py -q` -> `TypeError: add_page() got an unexpected keyword argument 'rotate'`.
- Step 3 edit `tests/support/pdfgen.py`: add imports `from barcode_detector.core.geometry import PageFrame, Pt, pt_to_pdfuser`; extend `Page`:
```python
    rotate: int = 0
    cropbox: tuple | None = None                  # (left, bottom, right, top) in user space

    @property
    def box(self):
        return self.cropbox or (0.0, 0.0, self.width, self.height)

    def frame(self) -> PageFrame:
        return PageFrame.from_box(self.box, self.rotate)

    def quad(self, x0, y0, x1, y1) -> bytes:
        """Path ops filling the frame-space rectangle (Pt, top-left origin) in user space."""
        f = self.frame()
        c = [pt_to_pdfuser(f, Pt(x, y)) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        return b"%.3f %.3f m %.3f %.3f l %.3f %.3f l %.3f %.3f l h f" % (c[0].x, c[0].y, c[1].x, c[1].y, c[2].x, c[2].y, c[3].x, c[3].y)

    def fill_rect(self, x0, y0, x1, y1, gray: float = 0.0) -> None:
        self.ops.append(b"%.3f g " % gray + self.quad(x0, y0, x1, y1))
```
and in `build()` change the page object to append `/Rotate` and `/CropBox`:
```python
            extra = b""
            if p.rotate:
                extra += b" /Rotate %d" % p.rotate
            if p.cropbox:
                extra += b" /CropBox [%s]" % b" ".join(b"%.3f" % v for v in p.cropbox)
            objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.3f %.3f] /Contents %d 0 R /Resources << >>%s >>"
                        % (p.width, p.height, c_no, extra))
```
- Step 4 (GREEN): all eight cases pass (this also re-confirms DR-008 at project level).
- Step 5: checkpoint (`test: generator rotation, crop box and frame space`).

### M1-T17 Synthetic PDF builder: barcodes at known frame positions

**Required skills/MCPs:** provana-tdd; library choice per DR-006 (assumed outcome A: stdlib writer plus zxing-cpp writer matrices; if DR-006 chose otherwise, stop and request a plan amendment).
**Files:** Create `tests/support/modules.py`; Modify `tests/support/pdfgen.py`; Create `tests/test_pdfgen_codes.py`.
**AC:** `draw_code` places qr, datamatrix, code128, code39 and pdf417 vector codes that, rendered at 300 DPI on 0 and 90 degree pages, decode to the generated text with the ink box within 1.5 pt of the placement. **Covers:** AD-17, OQ-11, FR-3.

- Step 1 `tests/test_pdfgen_codes.py`:
```python
import numpy as np, pypdfium2 as pdfium, pytest, zxingcpp
from barcode_detector.core.geometry import Px, px_to_pt
from support.pdfgen import PdfBuilder, draw_code

pytestmark = pytest.mark.req("AD-17", "FR-3")
CASES = [("qr", (30, 30, 110, 110)), ("datamatrix", (30, 30, 90, 90)), ("code128", (20, 40, 180, 80)),
         ("code39", (20, 40, 200, 80)), ("pdf417", (20, 40, 200, 90))]

@pytest.mark.parametrize("rot", [0, 90])
@pytest.mark.parametrize("kind,bbox", CASES)
def test_placed_code_decodes_and_sits_where_requested(kind, bbox, rot):
    b = PdfBuilder(); p = b.add_page(width=240, height=240, rotate=rot)
    placed = draw_code(p, kind, "GEN-" + kind.upper(), bbox)
    page = pdfium.PdfDocument(b.build())[0]
    a = page.render(scale=300 / 72, grayscale=True).to_numpy(); a = a[..., 0] if a.ndim == 3 else a
    assert any(r.text == "GEN-" + kind.upper() for r in zxingcpp.read_barcodes(a))
    ys, xs = np.where(a < 128)
    size = (a.shape[1], a.shape[0])
    tl = px_to_pt(p.frame(), size, Px(xs.min(), ys.min())); br = px_to_pt(p.frame(), size, Px(xs.max() + 1, ys.max() + 1))
    assert all(abs(g - w) <= 1.5 for g, w in zip((tl.x, tl.y, br.x, br.y), placed.bbox_pt))
```
- Step 2 (RED): `python -m pytest tests/test_pdfgen_codes.py -q` -> `ImportError: cannot import name 'draw_code'`.
- Step 3 `tests/support/modules.py` (the writer call is the only API-dependent line; match DR-005):
```python
import numpy as np
import zxingcpp

FORMATS = {"qr": "QRCode", "datamatrix": "DataMatrix", "code128": "Code128", "code39": "Code39", "pdf417": "PDF417"}


def modules(kind: str, text: str) -> np.ndarray:
    """0/1 matrix, 1 = dark, no quiet zone, one cell per module (one row for linear codes)."""
    fmt = getattr(zxingcpp.BarcodeFormat, FORMATS[kind])
    bitmap = zxingcpp.write_barcode(fmt, text, quiet_zone=0)          # per DR-005; adjust here only
    return (np.array(bitmap, dtype=np.uint8) == 0).astype(np.uint8)
```
append to `tests/support/pdfgen.py`:
```python
from support.modules import modules


@dataclass(frozen=True)
class Placed:
    kind: str
    text: str
    bbox_pt: tuple          # (x0, y0, x1, y1) in the visible frame, Pt


def draw_code(page: Page, kind: str, text: str, bbox_pt: tuple) -> Placed:
    x0, y0, x1, y1 = bbox_pt
    m = modules(kind, text)
    rows, cols = m.shape
    cw, ch = (x1 - x0) / cols, (y1 - y0) / rows
    ops = [b"0 g"]
    for r in range(rows):
        c = 0
        while c < cols:                      # one rectangle per horizontal run avoids anti-aliasing seams
            if m[r, c]:
                start = c
                while c < cols and m[r, c]:
                    c += 1
                ops.append(page.quad(x0 + start * cw, y0 + r * ch, x0 + c * cw, y0 + (r + 1) * ch))
            else:
                c += 1
    page.ops.append(b"\n".join(ops))
    return Placed(kind, text, (x0, y0, x1, y1))
```
- Step 4 (GREEN): all ten cases pass. A failing symbology is recorded and escalated (generator decision DR-006 reopened), not skipped.
- Step 5: checkpoint (`test: generator draws barcodes at known positions`).

### M1-T18 Synthetic PDF builder: raster-embedded codes and scanned pages

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `tests/support/pdfgen.py`; Create `tests/test_pdfgen_raster.py`.
**AC:** `draw_code_image` embeds a code as an image XObject that decodes after render; `scanned_page` produces a page whose only content is a full-page image, with an empty pdfium text layer, that still decodes. **Covers:** AD-17, FR-7 (scanned case), OQ-2.

- Step 1 `tests/test_pdfgen_raster.py`:
```python
import numpy as np, pypdfium2 as pdfium, pytest, zxingcpp
from support.pdfgen import PdfBuilder, draw_code_image, scanned_page

pytestmark = pytest.mark.req("AD-17", "FR-7")

def _gray(page, dpi=300):
    a = page.render(scale=dpi / 72, grayscale=True).to_numpy()
    return a[..., 0] if a.ndim == 3 else a

def test_image_embedded_code_decodes():
    b = PdfBuilder(); p = b.add_page()
    draw_code_image(p, "datamatrix", "IMG-DM", (40, 40, 100, 100))
    assert any(r.text == "IMG-DM" for r in zxingcpp.read_barcodes(_gray(pdfium.PdfDocument(b.build())[0])))

def test_scanned_page_has_no_text_layer_but_decodes():
    b = PdfBuilder()
    scanned_page(b, [("qr", "SCAN-QR", (40, 40, 120, 120))], width=240, height=240)
    page = pdfium.PdfDocument(b.build())[0]
    assert page.get_textpage().get_text_range().strip() == ""
    assert any(r.text == "SCAN-QR" for r in zxingcpp.read_barcodes(_gray(page)))
```
- Step 2 (RED): `python -m pytest tests/test_pdfgen_raster.py -q` -> `ImportError: cannot import name 'draw_code_image'`.
- Step 3 edit `tests/support/pdfgen.py`: add `import zlib` and `import numpy as np`; add to `Page` the field `images: list = field(default_factory=list)  # (name, width, height, gray bytes)`; in `build()` emit each image as an object before the page object and add `/XObject << /Im1 N 0 R ... >>` to the page `/Resources`:
```python
            refs = []
            for name, w, h, data in p.images:
                z = zlib.compress(data, 9)
                objs.append(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray "
                            b"/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n" % (w, h, len(z)) + z + b"\nendstream")
                refs.append(b"/%s %d 0 R" % (name.encode(), len(objs)))
            res = (b"/XObject << " + b" ".join(refs) + b" >>") if refs else b""
```
(use `res` in place of the empty `/Resources << >>`). Then:
```python
def _image_ops(page: Page, name: str, x0, y0, x1, y1) -> bytes:
    f = page.frame()
    o = pt_to_pdfuser(f, Pt(x0, y1)); bx = pt_to_pdfuser(f, Pt(x1, y1)); tp = pt_to_pdfuser(f, Pt(x0, y0))
    return b"q %.5f %.5f %.5f %.5f %.5f %.5f cm /%s Do Q" % (bx.x - o.x, bx.y - o.y, tp.x - o.x, tp.y - o.y, o.x, o.y, name.encode())


def draw_code_image(page: Page, kind: str, text: str, bbox_pt: tuple, px_per_module: int = 6) -> Placed:
    m = modules(kind, text)
    big = np.kron(m, np.ones((px_per_module, px_per_module), dtype=np.uint8))
    if m.shape[0] == 1:
        big = np.repeat(big, 40, axis=0)
    gray = (255 - big * 255).astype(np.uint8)
    name = f"Im{len(page.images) + 1}"
    page.images.append((name, gray.shape[1], gray.shape[0], gray.tobytes()))
    page.ops.append(_image_ops(page, name, *bbox_pt))
    return Placed(kind, text, bbox_pt)


def scanned_page(builder: "PdfBuilder", items, width=240.0, height=240.0, dpi=200) -> Page:
    """A page that is one full-page grayscale image (no text layer) holding the given (kind, text, bbox_pt) codes."""
    w_px, h_px, s = round(width * dpi / 72), round(height * dpi / 72), dpi / 72
    canvas = np.full((h_px, w_px), 255, dtype=np.uint8)
    for kind, text, (x0, y0, x1, y1) in items:
        m = modules(kind, text)
        cw_px, ch_px = max(1, round((x1 - x0) * s / m.shape[1])), max(1, round((y1 - y0) * s / m.shape[0]))
        tile = np.kron(m, np.ones((ch_px, cw_px), dtype=np.uint8))
        r0, c0 = round(y0 * s), round(x0 * s)
        canvas[r0:r0 + tile.shape[0], c0:c0 + tile.shape[1]] = 255 - tile * 255
    page = builder.add_page(width=width, height=height)
    page.images.append(("Scan1", w_px, h_px, canvas.tobytes()))
    page.ops.append(_image_ops(page, "Scan1", 0, 0, width, height))
    return page
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: generator raster and scanned pages`).

### M1-T19 Synthetic PDF builder: text with a named font

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `tests/support/pdfgen.py`; Create `tests/test_pdfgen_text.py`.
**AC:** `add_text` writes text in a named non-embedded font, upright in the visible frame on `/Rotate` 0 and 90 pages, extractable through pdfium with the expected string. **Covers:** FR-7, AD-17.

- Step 1 `tests/test_pdfgen_text.py`:
```python
import numpy as np, pypdfium2 as pdfium, pytest
from support.pdfgen import PdfBuilder

pytestmark = pytest.mark.req("FR-7", "AD-17")

@pytest.mark.parametrize("rot", [0, 90])
def test_text_is_extractable_and_visible_near_its_frame_position(rot):
    b = PdfBuilder(); p = b.add_page(width=240, height=240, rotate=rot)
    p.add_text("0123456789012", 40, 100, size=14, font="MICRTest")
    page = pdfium.PdfDocument(b.build())[0]
    assert page.get_textpage().get_text_range().strip() == "0123456789012"
    a = page.render(scale=2.0, grayscale=True).to_numpy(); a = a[..., 0] if a.ndim == 3 else a
    ys, xs = np.where(a < 160)
    assert abs(xs.min() / 2 - 40) < 6 and 85 < ys.mean() / 2 < 100          # baseline y=100, text rises above it
```
- Step 2 (RED): `python -m pytest tests/test_pdfgen_text.py -q` -> `AttributeError: 'Page' object has no attribute 'add_text'`.
- Step 3 edit `tests/support/pdfgen.py`: add `fonts: dict = field(default_factory=dict)` to `Page`; add `/Font << ... >>` to the page resources in `build()` (`b"/Font << " + b" ".join(b"/%s << /Type /Font /Subtype /Type1 /BaseFont /%s >>" % (k.encode(), v.encode()) for k, v in p.fonts.items()) + b" >>"` joined with the XObject part); and:
```python
    def add_text(self, text: str, x: float, y: float, size: float = 10.0, font: str = "Helvetica") -> None:
        """Text with its baseline starting at frame point (x, y), upright in the visible frame."""
        f = self.frame()
        o = pt_to_pdfuser(f, Pt(x, y)); ex = pt_to_pdfuser(f, Pt(x + 1, y)); up = pt_to_pdfuser(f, Pt(x, y - 1))
        key = next((k for k, v in self.fonts.items() if v == font), f"F{len(self.fonts) + 1}")
        self.fonts[key] = font
        esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")
        self.ops.append(b"BT /%s %.2f Tf %.5f %.5f %.5f %.5f %.3f %.3f Tm (%s) Tj ET" % (
            key.encode(), size, ex.x - o.x, ex.y - o.y, up.x - o.x, up.y - o.y, o.x, o.y, esc))
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: generator named-font text`).

### M1-T20 Synthetic PDF builder: invalid-input fixtures

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `tests/support/pdfgen.py`; Create `tests/test_pdfgen_invalid.py`.
**AC:** `not_a_pdf()`, `truncated(pdf)` and `password_protected()` each make `pypdfium2.PdfDocument` raise `PdfiumError`, with the encrypted case raising the password error code. **Covers:** FR-1, AD-17.

- Step 1 `tests/test_pdfgen_invalid.py`:
```python
import pypdfium2 as pdfium, pypdfium2.raw as raw, pytest
from support.pdfgen import PdfBuilder, not_a_pdf, password_protected, truncated

pytestmark = pytest.mark.req("FR-1", "AD-17")

def _code(data):
    with pytest.raises(pdfium.PdfiumError) as e:
        pdfium.PdfDocument(data)
    return e.value.err_code

def test_invalid_inputs_raise_expected_pdfium_errors():
    good = PdfBuilder(); good.add_page()
    assert _code(not_a_pdf()) == raw.FPDF_ERR_FORMAT
    assert _code(truncated(good.build())) == raw.FPDF_ERR_FORMAT
    assert _code(password_protected()) == raw.FPDF_ERR_PASSWORD
```
(Expected codes are the ones recorded in DR-010; update both the test and the helper if DR-010 recorded different behaviour.)
- Step 2 (RED): `python -m pytest tests/test_pdfgen_invalid.py -q` -> `ImportError: cannot import name 'not_a_pdf'`.
- Step 3 append to `tests/support/pdfgen.py`:
```python
def not_a_pdf() -> bytes:
    return b"PK\x03\x04 this is not a pdf"


def truncated(pdf: bytes, keep: float = 0.4) -> bytes:
    return pdf[: max(8, int(len(pdf) * keep))]


def password_protected() -> bytes:
    """A one-page document whose /Encrypt dictionary requires a password (content is not actually encrypted)."""
    hexs = b"<" + b"00" * 32 + b">"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Contents 4 0 R /Resources << >> >>",
            b"<< /Length 0 >>\nstream\n\nendstream",
            b"<< /Filter /Standard /V 1 /R 2 /O " + hexs + b" /U " + hexs + b" /P -4 >>"]
    return _assemble(objs, b"/Encrypt 5 0 R /ID [<00112233445566778899aabbccddeeff> <00112233445566778899aabbccddeeff>]")
```
- Step 4 (GREEN): passes. If DR-010 found this construction does not trigger the password error, replace the construction with one that does and note it in DR-010.
- Step 5: checkpoint (`test: generator invalid-input fixtures`).

### M1-T21 Shared fixtures, platform and real-data markers, skip-count summary

**Required skills/MCPs:** provana-tdd; [PII] (document ids are hashes).
**Files:** Create `tests/conftest.py`, `tests/test_conftest_helpers.py`.
**AC:** `real_data` tests skip when `BD_SAMPLE_DIR` is not a directory and the run summary prints `real_data skipped: N`; platform markers skip on the other OS; `doc_id` is the SHA-256 of the bytes; `fast_settings` selects in-process isolation. **Covers:** AD-17, FR-9, AD-10.

- Step 1 `tests/test_conftest_helpers.py`:
```python
import hashlib, types
import pytest
from conftest import doc_id, real_data_ready, skip_count_line

pytestmark = pytest.mark.req("AD-17", "AD-10")

def test_doc_id_is_a_content_hash():
    assert doc_id(b"abc") == hashlib.sha256(b"abc").hexdigest()

def test_real_data_ready_needs_an_existing_directory(tmp_path):
    assert real_data_ready({}) is False
    assert real_data_ready({"BD_SAMPLE_DIR": str(tmp_path / "missing")}) is False
    assert real_data_ready({"BD_SAMPLE_DIR": str(tmp_path)}) is True

def test_summary_counts_only_real_data_skips():
    stats = {"skipped": [types.SimpleNamespace(keywords={"real_data": 1}), types.SimpleNamespace(keywords={"other": 1})]}
    assert skip_count_line(stats) == "real_data skipped: 1"

def test_fast_settings_is_in_process(fast_settings):
    assert fast_settings.isolation == "inprocess"
```
- Step 2 (RED): `python -m pytest tests/test_conftest_helpers.py -q` -> `ImportError: cannot import name 'doc_id' from 'conftest'`.
- Step 3 `tests/conftest.py`:
```python
import dataclasses, hashlib, os, pathlib, sys

import pytest

from barcode_detector.core.settings import Settings
from support.pdfgen import PdfBuilder


def doc_id(data: bytes) -> str:
    """Documents are referred to by content hash everywhere (never by file name)."""
    return hashlib.sha256(data).hexdigest()


def real_data_ready(env=None) -> bool:
    env = os.environ if env is None else env
    d = env.get("BD_SAMPLE_DIR")
    return bool(d) and pathlib.Path(d).is_dir()


def skip_count_line(stats) -> str:
    n = sum(1 for r in stats.get("skipped", []) if "real_data" in getattr(r, "keywords", {}))
    return f"real_data skipped: {n}"


def pytest_collection_modifyitems(config, items):
    for item in items:
        if "windows_only" in item.keywords and sys.platform != "win32":
            item.add_marker(pytest.mark.skip(reason="Windows only"))
        if "linux_only" in item.keywords and not sys.platform.startswith("linux"):
            item.add_marker(pytest.mark.skip(reason="Linux only"))
        if "real_data" in item.keywords and not real_data_ready():
            item.add_marker(pytest.mark.skip(reason="BD_SAMPLE_DIR not set"))


def pytest_terminal_summary(terminalreporter):
    terminalreporter.write_line(skip_count_line(terminalreporter.stats))


@pytest.fixture
def fast_settings() -> Settings:
    return dataclasses.replace(Settings(), isolation="inprocess")


@pytest.fixture
def builder() -> PdfBuilder:
    return PdfBuilder()
```
- Step 4 (GREEN): passes; the last line of a full `python -m pytest tests -q` run shows `real_data skipped: 0`.
- Step 5: checkpoint (`test: shared fixtures and skip-count summary`).

### M1-T22 Staged-file guard and `.gitignore` coverage

**Required skills/MCPs:** provana-tdd; [PII]. Enabling the hook (`git config core.hooksPath`) is a user decision; this task only creates the files.
**Files:** Create `scripts/check_staged.py`, `.githooks/pre-commit`, `tests/test_staged_guard.py`; Modify `.gitignore` only if a required pattern is missing.
**AC:** `violations(paths)` flags any `.pdf`, image, Ground Truth, manifest, benchmark-output, `Sample data`, `.env`, `local.settings.json` or key file; `.gitignore` contains the required patterns; the hook calls the script. **Covers:** AD-17, FR-11, AD-11.

- Step 1 `tests/test_staged_guard.py`:
```python
import pathlib, sys
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_staged import violations  # noqa: E402

pytestmark = pytest.mark.req("AD-17", "FR-11", "AD-11")

@pytest.mark.parametrize("path", ["a/b.pdf", "x/SCAN.PDF", "page.png", "ground-truth/abc.json", "manifest.json",
                                  "benchmark-output/r.json", "Sample data/x.txt", ".env", "local.settings.json", "k.pem"])
def test_forbidden_paths_are_flagged(path):
    assert violations([path]) == [path]

@pytest.mark.parametrize("path", ["src/barcode_detector/core/limits.py", "schemas/response.schema.json", "local.settings.sample.json",
                                  "docs/plan/plan-index.md"])
def test_normal_paths_pass(path):
    assert violations([path]) == []

def test_gitignore_has_the_required_patterns():
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pat in ("Sample data/", "*.pdf", "ground-truth/", "benchmark-output/", "manifest*.json", "local.settings.json", ".env"):
        assert pat in text

def test_hook_runs_the_script():
    assert "check_staged.py" in (ROOT / ".githooks" / "pre-commit").read_text(encoding="utf-8")
```
- Step 2 (RED): `python -m pytest tests/test_staged_guard.py -q` -> `ModuleNotFoundError: check_staged` (collection error).
- Step 3 `scripts/check_staged.py`:
```python
import fnmatch, subprocess, sys

DENY_SUFFIX = (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".pem", ".pfx", ".key")
DENY_DIRS = ("ground-truth", "benchmark-output", "Sample data", "data")
DENY_NAMES = ("manifest*.json", ".env", ".env.*", "local.settings.json")


def violations(paths):
    bad = []
    for p in paths:
        norm = p.replace("\\", "/")
        parts, name = norm.split("/"), norm.rsplit("/", 1)[-1]
        if (norm.lower().endswith(DENY_SUFFIX) or any(d in parts[:-1] for d in DENY_DIRS)
                or any(fnmatch.fnmatch(name, pat) for pat in DENY_NAMES)):
            bad.append(p)
    return bad


def main() -> int:
    staged = subprocess.run(["git", "diff", "--cached", "--name-only"], capture_output=True, text=True).stdout.split("\n")
    bad = violations([s for s in staged if s])
    if bad:
        print(f"blocked: {len(bad)} staged file(s) match the PII/secret deny rules")   # counts only, never names
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
```
`.githooks/pre-commit`: `#!/bin/sh` then `python scripts/check_staged.py || exit 1`. Note in the checkpoint message that the owner enables it with `git config core.hooksPath .githooks` if they want it.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`chore: staged-file guard`).
