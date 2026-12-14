# M4 — Contract, serialiser and Azure adapter

**Part of:** `docs/plan/plan-index.md`. **Depends on:** M3. **Blocks:** M5 (privacy tests go through the handler), M7 (the UI proxies to this endpoint).

**Goal.** Publish the versioned JSON Schema (`schemas/response.schema.json`), serialise `DetectionResult` through the only code allowed to unwrap decoded text, and build the thin Azure adapter: request checks, error mapping, default-deny authentication seam, the v2-model `function_app.py`, `host.json` and a secret-free local settings template. The adapter holds no detection logic (AD-1).

**Exit criteria.** Every response and error produced by the handler validates against the schema; schema changes without a `schema_version` change fail a test; every rejection path returns the documented 4xx with a fixed message; the route is function-level unless dev-anonymous mode on loopback is explicitly set; `host.json` carries the DR-012 values.

**Execution notes.** Contract text is `docs/spec-barcode-detector/response-contract.md`. The handler is a pure function over bytes and headers so it is testable without the Azure SDK; `app.py` is the only module that imports `azure.functions`. Run the adapter tests with the venv that has the `azure` extra installed.

---

### M4-T01 Response JSON Schema

**Required skills/MCPs:** provana-tdd.
**Files:** Create `schemas/response.schema.json`, `tests/support/contract.py`, `tests/test_schema_shape.py`.
**AC:** The schema is a valid Draft 2020-12 schema that accepts a complete success body, an error body and each page status variant, and rejects a body missing `pages`, an `ok` page without `detections`, a decoded detection without text, and an unknown `type`. **Covers:** FR-8, AD-7.

- Step 1 `tests/support/contract.py`:
```python
import copy, json, pathlib
import jsonschema

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "schemas" / "response.schema.json").read_text(encoding="utf-8")) if (ROOT / "schemas" / "response.schema.json").exists() else None


def errors(doc):
    v = jsonschema.Draft202012Validator(SCHEMA)
    return sorted((e.json_path, e.validator) for e in v.iter_errors(doc))       # never the instance values


def assert_valid(doc):
    assert not errors(doc), errors(doc)[:3]


def valid_doc():
    det = {"type": "qr", "polygon_pt": [[0, 0], [10, 0], [10, 10], [0, 10]], "bbox_pt": [0, 0, 10, 10],
           "polygon_px": [[0, 0], [40, 0], [40, 40], [0, 40]], "bbox_px": [0, 0, 40, 40], "decoded": True,
           "confidence": 0.9, "text": "x", "text_encoding": "utf-8"}
    page = {"page": 1, "status": "ok", "width_pt": 240.0, "height_pt": 240.0, "width_px": 1000, "height_px": 1000,
            "other_lines": "checked", "detections": [det]}
    return copy.deepcopy({"schema_version": "1.0", "request_id": "a" * 32, "config_hash": "b" * 64, "render_dpi": 300,
                          "page_count": 1, "complete": True, "pages": [page]})
```
`tests/test_schema_shape.py`:
```python
import copy
import jsonschema, pytest
from support import contract
from support.contract import assert_valid, errors, valid_doc

pytestmark = pytest.mark.req("FR-8", "AD-7")

def test_schema_is_a_valid_2020_12_schema():
    assert contract.SCHEMA is not None
    jsonschema.Draft202012Validator.check_schema(contract.SCHEMA)

def test_valid_documents():
    assert_valid(valid_doc())
    d = valid_doc(); d["pages"] += [{"page": 2, "status": "error", "error": {"code": "page_timeout", "message": "m"}},
                                    {"page": 3, "status": "not_processed"}]; d["page_count"] = 3; d["complete"] = False
    assert_valid(d)
    assert_valid({"schema_version": "1.0", "error": {"code": "invalid_pdf", "message": "m"}})

def _bad(mutate):
    d = valid_doc(); mutate(d); return errors(d)

@pytest.mark.parametrize("mutate", [
    lambda d: d.pop("pages"),
    lambda d: d["pages"][0].pop("detections"),
    lambda d: d["pages"][0]["detections"][0].update(text=None, text_encoding=None),     # decoded=true needs text
    lambda d: d["pages"][0]["detections"][0].update(type="qrcode"),
    lambda d: d["pages"][0]["detections"][0].update(confidence=1.2),
    lambda d: d["pages"][0]["detections"][0]["polygon_pt"].pop(),
    lambda d: d["pages"][0].update(status="not_processed"),                              # not_processed must not carry detections
])
def test_invalid_documents_are_rejected(mutate):
    assert _bad(mutate)
```
- Step 2 (RED): `python -m pytest tests/test_schema_shape.py -q` -> `assert contract.SCHEMA is not None` fails (file absent).
- Step 3 `schemas/response.schema.json`:
```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:provana:barcode-detector:response",
  "title": "Barcode Detector response",
  "oneOf": [{"$ref": "#/$defs/success"}, {"$ref": "#/$defs/error_body"}],
  "$defs": {
    "version": {"const": "1.0"},
    "point": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
    "polygon": {"type": "array", "items": {"$ref": "#/$defs/point"}, "minItems": 4, "maxItems": 4},
    "bbox": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4},
    "type": {"enum": ["qr", "microqr", "rmqr", "datamatrix", "aztec", "pdf417", "maxicode", "code128", "code39", "code93",
                      "codabar", "itf", "ean8", "ean13", "upca", "upce", "databar", "databar_expanded", "databar_limited",
                      "dxfilmedge", "unknown", "other"]},
    "error": {
      "type": "object", "additionalProperties": false, "required": ["code", "message"],
      "properties": {
        "code": {"enum": ["bad_request", "unauthorized", "payload_too_large", "unsupported_media_type", "not_a_pdf",
                          "invalid_pdf", "encrypted_pdf", "page_limit_exceeded", "internal_error", "page_timeout",
                          "page_crashed", "page_memory_exceeded", "page_too_large", "page_failed"]},
        "message": {"type": "string", "minLength": 1}
      }
    },
    "detection": {
      "type": "object", "additionalProperties": false,
      "required": ["type", "polygon_pt", "bbox_pt", "polygon_px", "bbox_px", "decoded", "confidence", "text", "text_encoding"],
      "properties": {
        "type": {"$ref": "#/$defs/type"}, "polygon_pt": {"$ref": "#/$defs/polygon"}, "bbox_pt": {"$ref": "#/$defs/bbox"},
        "polygon_px": {"$ref": "#/$defs/polygon"}, "bbox_px": {"$ref": "#/$defs/bbox"}, "decoded": {"type": "boolean"},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "text": {"type": ["string", "null"]}, "text_encoding": {"enum": ["utf-8", "base64", null]}
      },
      "if": {"properties": {"decoded": {"const": true}}},
      "then": {"properties": {"text": {"type": "string"}, "text_encoding": {"enum": ["utf-8", "base64"]}}},
      "else": {"properties": {"text": {"type": "null"}, "text_encoding": {"type": "null"}}}
    },
    "page": {
      "type": "object", "additionalProperties": false, "required": ["page", "status"],
      "properties": {
        "page": {"type": "integer", "minimum": 1}, "status": {"enum": ["ok", "error", "not_processed"]},
        "width_pt": {"type": "number", "exclusiveMinimum": 0}, "height_pt": {"type": "number", "exclusiveMinimum": 0},
        "width_px": {"type": "integer", "minimum": 1}, "height_px": {"type": "integer", "minimum": 1},
        "other_lines": {"enum": ["checked", "not_available"]},
        "detections": {"type": "array", "items": {"$ref": "#/$defs/detection"}},
        "error": {"$ref": "#/$defs/error"}
      },
      "allOf": [
        {"if": {"properties": {"status": {"const": "ok"}}},
         "then": {"required": ["width_pt", "height_pt", "width_px", "height_px", "other_lines", "detections"], "not": {"required": ["error"]}}},
        {"if": {"properties": {"status": {"const": "error"}}},
         "then": {"required": ["error"], "not": {"required": ["detections"]}}},
        {"if": {"properties": {"status": {"const": "not_processed"}}},
         "then": {"not": {"anyOf": [{"required": ["detections"]}, {"required": ["error"]}]}}}
      ]
    },
    "success": {
      "type": "object", "additionalProperties": false,
      "required": ["schema_version", "request_id", "config_hash", "render_dpi", "page_count", "complete", "pages"],
      "properties": {
        "schema_version": {"$ref": "#/$defs/version"}, "request_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
        "config_hash": {"type": "string", "pattern": "^[0-9a-f]{64}$"}, "render_dpi": {"type": "integer", "minimum": 1},
        "page_count": {"type": "integer", "minimum": 0}, "complete": {"type": "boolean"},
        "pages": {"type": "array", "items": {"$ref": "#/$defs/page"}}
      }
    },
    "error_body": {
      "type": "object", "additionalProperties": false, "required": ["schema_version", "error"],
      "properties": {"schema_version": {"$ref": "#/$defs/version"}, "error": {"$ref": "#/$defs/error"}}
    }
  }
}
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(contract): response JSON Schema v1.0`).

### M4-T02 Drift guard and schema-version pin

**Required skills/MCPs:** provana-tdd.
**Files:** Create `tests/schema_pin.json`, `tests/test_schema_drift.py`.
**AC:** The schema `type` enum equals `Symbology` plus `other`; the error-code enum equals `ErrorCode`; the schema version equals `SCHEMA_VERSION`; a change to the schema content without a `schema_version` change fails. **Covers:** FR-8, AD-7.

- Step 1 `tests/test_schema_drift.py`:
```python
import hashlib, json, pathlib
import pytest
from barcode_detector.core.errors import ErrorCode
from barcode_detector.core.models import SCHEMA_VERSION, Symbology
from support.contract import SCHEMA

pytestmark = pytest.mark.req("FR-8", "AD-7")
PIN = json.loads((pathlib.Path(__file__).parent / "schema_pin.json").read_text(encoding="utf-8"))

def test_type_enum_matches_symbology_plus_other():
    assert set(SCHEMA["$defs"]["type"]["enum"]) == {s.value for s in Symbology} | {"other"}

def test_error_codes_match():
    assert set(SCHEMA["$defs"]["error"]["properties"]["code"]["enum"]) == {c.value for c in ErrorCode}

def test_version_matches_code():
    assert SCHEMA["$defs"]["version"]["const"] == SCHEMA_VERSION

def test_schema_change_requires_a_version_bump():
    canon = json.dumps(SCHEMA, sort_keys=True, separators=(",", ":")).encode()
    sha = hashlib.sha256(canon).hexdigest()
    if sha != PIN["schema_sha256"]:
        assert SCHEMA["$defs"]["version"]["const"] != PIN["schema_version"], "schema changed: bump schema_version and update tests/schema_pin.json"
    else:
        assert SCHEMA["$defs"]["version"]["const"] == PIN["schema_version"]
```
- Step 2 (RED): `python -m pytest tests/test_schema_drift.py -q` -> `FileNotFoundError: schema_pin.json`.
- Step 3: compute the canonical hash and write the pin:
`python -c "import json,hashlib;s=json.load(open('schemas/response.schema.json',encoding='utf-8'));print(hashlib.sha256(json.dumps(s,sort_keys=True,separators=(',',':')).encode()).hexdigest())"` and create `tests/schema_pin.json` = `{"schema_version": "1.0", "schema_sha256": "<that hash>"}`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test(contract): drift guard and version pin`).

### M4-T03 Serialiser: detection and page fields

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `src/barcode_detector/core/serialise.py`, `tests/test_serialise_basic.py`; Modify `src/barcode_detector/core/__init__.py` is NOT changed (adapters import `core.serialise` directly; it is on the public allow-list).
**AC:** `to_response_dict` emits the contract fields for an `ok` page with a decoded detection and an Other-type line, and `encode_json` produces UTF-8 JSON that rejects non-finite numbers; the output validates against the schema. **Covers:** FR-2, FR-8, AD-7.

- Step 1 `tests/test_serialise_basic.py`:
```python
import json
import pytest
from barcode_detector.core.geometry import Pt, Px
from barcode_detector.core.models import Detection, DetectionResult, OtherLines, PageResult, PageStatus, Symbology
from barcode_detector.core.sensitive import Sensitive
from barcode_detector.core.serialise import encode_json, to_response_dict
from support.contract import assert_valid

pytestmark = pytest.mark.req("FR-2", "FR-8", "AD-7")
P_PT = (Pt(0, 0), Pt(10, 0), Pt(10, 10), Pt(0, 10)); P_PX = (Px(0, 0), Px(40, 0), Px(40, 40), Px(0, 40))

def det(symbology=Symbology.QR, decoded=True, text=b"hello"):
    return Detection(symbology, P_PT, (0, 0, 10, 10), P_PX, (0, 0, 40, 40), decoded, 0.9 if decoded else 1.0,
                     Sensitive(text) if decoded else None)

def result(dets):
    page = PageResult(page=1, status=PageStatus.OK, width_pt=240.0, height_pt=240.0, width_px=1000, height_px=1000,
                      other_lines=OtherLines.CHECKED, detections=tuple(dets))
    return DetectionResult(request_id="a" * 32, config_hash="b" * 64, render_dpi=300, page_count=1, pages=(page,))

def test_fields_and_schema_validity():
    doc = to_response_dict(result([det(), det(None, decoded=False)]))
    assert_valid(doc)
    d0, d1 = doc["pages"][0]["detections"]
    assert d0["type"] == "qr" and d0["text"] == "hello" and d0["bbox_pt"] == [0, 0, 10, 10] and d0["polygon_px"][1] == [40, 0]
    assert d1["type"] == "other" and d1["decoded"] is False and d1["text"] is None
    assert doc["complete"] is True and doc["page_count"] == 1 and doc["render_dpi"] == 300

def test_encode_json_is_utf8_and_rejects_nan():
    assert json.loads(encode_json({"a": "é"})) == {"a": "é"}
    with pytest.raises(ValueError):
        encode_json({"a": float("nan")})
```
- Step 2 (RED): `python -m pytest tests/test_serialise_basic.py -q` -> `ModuleNotFoundError: ...serialise`.
- Step 3 `core/serialise.py`:
```python
"""Response serialiser: the ONLY module that calls Sensitive.unwrap() (AD-10)."""
import json

from barcode_detector.core.models import DetectionResult


def _pt(p):
    return [p.x, p.y]


def _detection(d) -> dict:
    return {"type": d.type_value, "polygon_pt": [_pt(p) for p in d.polygon_pt], "bbox_pt": list(d.bbox_pt),
            "polygon_px": [_pt(p) for p in d.polygon_px], "bbox_px": list(d.bbox_px), "decoded": d.decoded,
            "confidence": d.confidence, "text": None if d.text is None else d.text.unwrap().decode("utf-8", "replace"),
            "text_encoding": None if d.text is None else "utf-8"}


def _page(p) -> dict:
    out = {"page": p.page, "status": p.status.value}
    if p.status.value == "ok":
        out.update(width_pt=p.width_pt, height_pt=p.height_pt, width_px=p.width_px, height_px=p.height_px,
                   other_lines=p.other_lines.value, detections=[_detection(d) for d in p.detections])
    return out


def to_response_dict(r: DetectionResult) -> dict:
    return {"schema_version": r.schema_version, "request_id": r.request_id, "config_hash": r.config_hash,
            "render_dpi": r.render_dpi, "page_count": r.page_count, "complete": r.complete,
            "pages": [_page(p) for p in r.pages]}


def encode_json(doc: dict) -> bytes:
    return json.dumps(doc, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
```
(The lossy `"replace"` decode is replaced in T04; error pages are added in T05.)
- Step 4 (GREEN): passes. The guard `tests/test_sensitive_usage.py` still passes (`core/serialise.py` is on its allow-list).
- Step 5: checkpoint (`feat(core): response serialiser`).

### M4-T04 Decoded bytes: UTF-8 text or base64, exactly as decoded

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Modify `src/barcode_detector/core/serialise.py`; Create `tests/test_serialise_text.py`.
**AC:** Valid UTF-8 bytes appear as `text` with `text_encoding=utf-8` unchanged; other bytes appear as base64 with `text_encoding=base64` that decodes to the original bytes; undecoded detections have null text and encoding. **Covers:** FR-6, AD-7 (binary payload rule, assumption A-1).

- Step 1 `tests/test_serialise_text.py`:
```python
import base64
import pytest
from barcode_detector.core.serialise import to_response_dict
from support.contract import assert_valid
from test_serialise_basic import det, result

pytestmark = pytest.mark.req("FR-6", "AD-7")

def _one(text):
    doc = to_response_dict(result([det(text=text)]))
    assert_valid(doc)
    return doc["pages"][0]["detections"][0]

def test_utf8_text_is_returned_unchanged():
    d = _one("Zürich 123 €".encode("utf-8"))
    assert d["text"] == "Zürich 123 €" and d["text_encoding"] == "utf-8"

def test_binary_payload_is_base64_and_lossless():
    raw = b"\xff\xfe\x00\x80binary"
    d = _one(raw)
    assert d["text_encoding"] == "base64" and base64.b64decode(d["text"]) == raw

def test_control_characters_survive_json_round_trip():
    assert _one(b"line1\nline2\t\x01")["text"] == "line1\nline2\t\x01"
```
- Step 2 (RED): `python -m pytest tests/test_serialise_text.py -q` -> the binary case fails (`replace` corrupts bytes, encoding stays `utf-8`).
- Step 3 replace the text handling in `serialise.py`:
```python
import base64


def _text_fields(text):
    if text is None:
        return None, None
    raw = text.unwrap()
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return base64.b64encode(raw).decode("ascii"), "base64"
```
and use it in `_detection` for `text` and `text_encoding`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): text or base64 for decoded bytes`).

### M4-T05 Serialiser: page error and not-processed variants

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/serialise.py`; Create `tests/test_serialise_pages.py`.
**AC:** An `error` page carries `{code, message}` with a fixed message and no detections; a `not_processed` page carries neither; `complete` is false when any page is not `ok`; a zero-detection `ok` page has an empty list; all variants validate. **Covers:** FR-1, AD-7, OQ-13.

- Step 1 `tests/test_serialise_pages.py`:
```python
import pytest
from barcode_detector.core.errors import ErrorCode
from barcode_detector.core.models import DetectionResult, OtherLines, PageResult, PageStatus
from barcode_detector.core.serialise import to_response_dict
from support.contract import assert_valid

pytestmark = pytest.mark.req("FR-1", "AD-7")

def test_page_variants():
    pages = (PageResult(page=1, status=PageStatus.OK, width_pt=100.0, height_pt=100.0, width_px=417, height_px=417, other_lines=OtherLines.NOT_AVAILABLE),
             PageResult(page=2, status=PageStatus.ERROR, error_code=ErrorCode.PAGE_TIMEOUT),
             PageResult(page=3, status=PageStatus.NOT_PROCESSED))
    doc = to_response_dict(DetectionResult(request_id="a" * 32, config_hash="b" * 64, render_dpi=300, page_count=3, pages=pages))
    assert_valid(doc)
    p1, p2, p3 = doc["pages"]
    assert p1["detections"] == [] and p1["other_lines"] == "not_available"
    assert p2["error"]["code"] == "page_timeout" and p2["error"]["message"] and "detections" not in p2
    assert set(p3) == {"page", "status"} and doc["complete"] is False
```
- Step 2 (RED): `python -m pytest tests/test_serialise_pages.py -q` -> schema error (`error` missing on the error page).
- Step 3 edit `serialise.py`: add the message table and the error branch (the table is the single place for fixed messages, reused by T06):
```python
from barcode_detector.core.errors import ErrorCode

MESSAGES = {
    ErrorCode.BAD_REQUEST: "The request is malformed.",
    ErrorCode.UNAUTHORIZED: "The caller is not authorised.",
    ErrorCode.PAYLOAD_TOO_LARGE: "The request body exceeds the size limit.",
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: "The content type is not supported.",
    ErrorCode.NOT_A_PDF: "The request body is not a PDF.",
    ErrorCode.INVALID_PDF: "The request body is not a readable PDF.",
    ErrorCode.ENCRYPTED_PDF: "The PDF requires a password.",
    ErrorCode.PAGE_LIMIT_EXCEEDED: "The PDF has more pages than the limit.",
    ErrorCode.INTERNAL_ERROR: "An internal error occurred.",
    ErrorCode.PAGE_TIMEOUT: "The page exceeded its time budget.",
    ErrorCode.PAGE_CRASHED: "Processing the page failed.",
    ErrorCode.PAGE_MEMORY_EXCEEDED: "The page exceeded its memory limit.",
    ErrorCode.PAGE_TOO_LARGE: "The page is too large to process.",
    ErrorCode.PAGE_FAILED: "Processing the page failed.",
}
```
and in `_page`: `elif p.status.value == "error": out["error"] = {"code": p.error_code.value, "message": MESSAGES[p.error_code]}`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): page error and not-processed serialisation`).

### M4-T06 Error body builder

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Modify `src/barcode_detector/core/serialise.py`; Create `tests/test_error_body.py`.
**AC:** `error_body(code)` validates against the schema for every `ErrorCode`, uses the fixed message, and contains no other text. **Covers:** FR-8, AD-7, AD-10.

- Step 1 `tests/test_error_body.py`:
```python
import pytest
from barcode_detector.core.errors import ErrorCode
from barcode_detector.core.serialise import MESSAGES, error_body
from support.contract import assert_valid

pytestmark = pytest.mark.req("FR-8", "AD-7", "AD-10")

@pytest.mark.parametrize("code", list(ErrorCode))
def test_every_code_has_a_valid_fixed_body(code):
    body = error_body(code)
    assert_valid(body)
    assert body == {"schema_version": "1.0", "error": {"code": code.value, "message": MESSAGES[code]}}

def test_messages_are_static_and_content_free():
    assert set(MESSAGES) == set(ErrorCode)
    assert all(m.endswith(".") and "{" not in m and "%" not in m for m in MESSAGES.values())
```
- Step 2 (RED): `python -m pytest tests/test_error_body.py -q` -> `ImportError: cannot import name 'error_body'`.
- Step 3 append to `serialise.py`:
```python
def error_body(code: ErrorCode) -> dict:
    return {"schema_version": "1.0", "error": {"code": code.value, "message": MESSAGES[code]}}
```
(use `SCHEMA_VERSION` from `core.models` instead of the literal).
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): error body builder`).

### M4-T07 Fixed precision in the serialised output

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/serialise.py`; Create `tests/test_serialise_precision.py`.
**AC:** Every number in `polygon_pt`, `bbox_pt`, `polygon_px`, `bbox_px`, `width_pt`, `height_pt` and `confidence` has at most 2 decimals (4 for confidence) in the output even if the model held more. **Covers:** AD-2 (0.01 pt precision), A1.

- Step 1 `tests/test_serialise_precision.py`:
```python
import pytest
from barcode_detector.core.geometry import Pt, Px
from barcode_detector.core.models import Detection, Symbology
from barcode_detector.core.sensitive import Sensitive
from barcode_detector.core.serialise import to_response_dict
from test_serialise_basic import result

pytestmark = pytest.mark.req("AD-2")

def test_numbers_are_rounded_on_output():
    d = Detection(Symbology.QR, (Pt(0.123456, 0.987654), Pt(10.004, 0), Pt(10, 10), Pt(0, 10)), (0, 0, 10.004, 10),
                  (Px(0.126, 0), Px(40, 0), Px(40, 40), Px(0, 40)), (0, 0, 40, 40), True, 0.91234567, Sensitive(b"x"))
    out = to_response_dict(result([d]))["pages"][0]["detections"][0]
    assert out["polygon_pt"][0] == [0.12, 0.99] and out["bbox_pt"][2] == 10.0 and out["polygon_px"][0][0] == 0.13
    assert out["confidence"] == 0.9123
```
- Step 2 (RED): `python -m pytest tests/test_serialise_precision.py -q` -> `assert [0.123456, 0.987654] == [0.12, 0.99]`.
- Step 3 edit `_pt`, the `bbox_*` lists and `confidence` in `serialise.py`: `_n = lambda v: round(v, 2) + 0.0`; `_pt(p) -> [_n(p.x), _n(p.y)]`; `list(map(_n, d.bbox_pt))`; `round(d.confidence, 4)`; page `width_pt`/`height_pt` through `_n`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): fixed output precision`).

### M4-T08 Handler success path: multi-page 200

**Required skills/MCPs:** provana-tdd; [PII]; [AZ] none (the handler is SDK-free).
**Files:** Create `src/barcode_detector/adapters/__init__.py`, `src/barcode_detector/adapters/azure/__init__.py` (both empty), `src/barcode_detector/adapters/azure/handler.py`, `tests/support/http.py`, `tests/test_handler_success.py`.
**AC:** A valid 3-page synthetic PDF returns HTTP 200 with a body that validates against the schema, lists all 3 pages in order, shows the pages' statuses and an empty `detections` list on the code-free pages; `repr(HttpResult)` shows no body. **Covers:** FR-1, AD-1, AD-7.

- Step 1 `tests/support/http.py`:
```python
import json
from barcode_detector.adapters.azure.handler import handle_detect


def allow_all(headers, settings) -> bool:
    return True


def call(pdf: bytes, settings, *, ctype="application/pdf", extra=None, **kw):
    return handle_detect(pdf, {"Content-Type": ctype, **(extra or {})}, settings, authenticate=allow_all, **kw)


def body(result) -> dict:
    return json.loads(result.body)
```
`tests/test_handler_success.py`:
```python
import dataclasses
import pytest
from support.contract import assert_valid
from support.http import body, call
from support.pdfgen import PdfBuilder, draw_code

pytestmark = pytest.mark.req("FR-1", "AD-1", "AD-7")

def test_three_pages_in_one_response(fast_settings):
    b = PdfBuilder()
    draw_code(b.add_page(width=240, height=240), "qr", "HTTP-1", (30, 30, 110, 110))
    b.add_page(width=240, height=240); b.add_page(width=240, height=240)
    res = call(b.build(), dataclasses.replace(fast_settings, render_dpi=200))
    assert res.status == 200 and res.content_type == "application/json"
    doc = body(res)
    assert_valid(doc)
    assert [p["page"] for p in doc["pages"]] == [1, 2, 3] and doc["complete"] is True
    assert doc["pages"][0]["detections"] and doc["pages"][1]["detections"] == [] and doc["pages"][2]["status"] == "ok"

def test_http_result_repr_hides_the_body(fast_settings):
    b = PdfBuilder(); b.add_page(width=100, height=100)
    assert "pages" not in repr(call(b.build(), fast_settings))
```
- Step 2 (RED): `python -m pytest tests/test_handler_success.py -q` -> `ModuleNotFoundError: ...adapters.azure.handler`.
- Step 3 `adapters/azure/handler.py`:
```python
"""HTTP adapter logic as a pure function over bytes and headers. No detection logic, no Azure SDK (AD-1)."""
from dataclasses import dataclass, field

from barcode_detector.core import detect
from barcode_detector.core.errors import DetectorError, ErrorCode
from barcode_detector.core.serialise import encode_json, error_body, to_response_dict

HTTP_STATUS = {ErrorCode.BAD_REQUEST: 400, ErrorCode.UNAUTHORIZED: 401, ErrorCode.PAYLOAD_TOO_LARGE: 413,
               ErrorCode.UNSUPPORTED_MEDIA_TYPE: 415, ErrorCode.NOT_A_PDF: 422, ErrorCode.INVALID_PDF: 422,
               ErrorCode.ENCRYPTED_PDF: 422, ErrorCode.PAGE_LIMIT_EXCEEDED: 422, ErrorCode.INTERNAL_ERROR: 500}


@dataclass(frozen=True)
class HttpResult:
    status: int
    body: bytes = field(repr=False)
    content_type: str = "application/json"


def error_result(code: ErrorCode) -> HttpResult:
    return HttpResult(HTTP_STATUS.get(code, 500), encode_json(error_body(code)))


def handle_detect(body: bytes, headers, settings, *, runner_factory=None, authenticate=None) -> HttpResult:
    result = detect(body, settings, runner_factory=runner_factory)
    return HttpResult(200, encode_json(to_response_dict(result)))
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(adapter): detect handler success path`).

### M4-T09 Content type and PDF header checks

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/adapters/azure/handler.py`; Create `tests/test_handler_input.py`.
**AC:** A content type other than `application/pdf` or `application/octet-stream` returns 415 `unsupported_media_type`; an empty body or a body without `%PDF-` in its first 1 KB returns 422 `not_a_pdf`; both bodies validate and contain only the fixed message. **Covers:** FR-1, FR-8 (F-2, F-3).

- Step 1 `tests/test_handler_input.py`:
```python
import pytest
from support.contract import assert_valid
from support.http import body, call
from support.pdfgen import not_a_pdf

pytestmark = pytest.mark.req("FR-1", "FR-8")

@pytest.mark.parametrize("pdf,ctype,status,code", [
    (b"%PDF-1.7 x", "image/png", 415, "unsupported_media_type"),
    (b"%PDF-1.7 x", "", 415, "unsupported_media_type"),
    (not_a_pdf(), "application/pdf", 422, "not_a_pdf"),
    (b"", "application/pdf", 422, "not_a_pdf"),
    (b"x" * 2000 + b"%PDF-", "application/octet-stream", 422, "not_a_pdf"),     # header must be near the start
])
def test_rejections(pdf, ctype, status, code, fast_settings):
    res = call(pdf, fast_settings, ctype=ctype)
    assert res.status == status
    doc = body(res)
    assert_valid(doc)
    assert doc["error"]["code"] == code

def test_charset_suffix_on_content_type_is_accepted(fast_settings):
    assert call(not_a_pdf(), fast_settings, ctype="application/pdf; charset=binary").status == 422     # passes the type check, fails the header check
```
- Step 2 (RED): `python -m pytest tests/test_handler_input.py -q` -> status 200/500 instead of 415 (no checks yet).
- Step 3 edit `handle_detect` (wrap everything in the final form; later tasks add their steps):
```python
def handle_detect(body, headers, settings, *, runner_factory=None, authenticate=None) -> HttpResult:
    h = {k.lower(): v for k, v in headers.items()}
    if h.get("content-type", "").split(";")[0].strip().lower() not in ("application/pdf", "application/octet-stream"):
        return error_result(ErrorCode.UNSUPPORTED_MEDIA_TYPE)
    if not body or b"%PDF-" not in body[:1024]:
        return error_result(ErrorCode.NOT_A_PDF)
    result = detect(body, settings, runner_factory=runner_factory)
    return HttpResult(200, encode_json(to_response_dict(result)))
```
- Step 4 (GREEN): passes; T08 still passes.
- Step 5: checkpoint (`feat(adapter): content type and PDF header checks`).

### M4-T10 Body size: declared and actual

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/adapters/azure/handler.py`; Create `tests/test_handler_size.py`.
**AC:** A declared `Content-Length` or an actual body over `max_body_bytes` returns 413 before any parsing; a non-numeric `Content-Length` returns 400 `bad_request`; a body exactly at the limit is not rejected for size. **Covers:** AD-8, FR-1 (F-1).

- Step 1 `tests/test_handler_size.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.limits import Limits
from support.http import body, call
from support.pdfgen import PdfBuilder

pytestmark = pytest.mark.req("AD-8", "FR-1")

def _s(base, n):
    return dataclasses.replace(base, limits=Limits(max_body_bytes=n))

def test_actual_size_over_limit(fast_settings):
    r = call(b"%PDF-" + b"x" * 996, _s(fast_settings, 1000))
    assert (r.status, body(r)["error"]["code"]) == (413, "payload_too_large")

def test_declared_size_over_limit_even_if_body_is_small(fast_settings):
    r = call(b"%PDF-1.7", _s(fast_settings, 1000), extra={"Content-Length": "5000"})
    assert r.status == 413

def test_bad_content_length_is_a_bad_request(fast_settings):
    assert call(b"%PDF-1.7", fast_settings, extra={"Content-Length": "abc"}).status == 400

def test_body_at_the_limit_passes_the_size_check(fast_settings):
    b = PdfBuilder(); b.add_page(width=50, height=50)
    pdf = b.build()
    assert len(pdf) < 1000
    padded = pdf + b"\n" * (1000 - len(pdf))                  # trailing bytes after %%EOF are tolerated by the PDF engine
    assert call(padded, _s(fast_settings, 1000)).status == 200
```
- Step 2 (RED): `python -m pytest tests/test_handler_size.py -q` -> status is 422/500, not 413.
- Step 3 edit `handle_detect`: after the content-type check add
```python
    try:
        declared = int(h["content-length"]) if "content-length" in h else None
    except ValueError:
        return error_result(ErrorCode.BAD_REQUEST)
    try:
        check_body_size(settings.limits, declared, len(body))
    except DetectorError as e:
        return error_result(e.code)
```
(import `check_body_size` from `core.limits`; the narrow `try` is deliberate: mapping of errors raised by `detect` is the next task's failing test, and the full single-`try` form arrives in T13).
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(adapter): body size checks`).

### M4-T11 Corrupt and encrypted PDFs return 4xx

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Modify `src/barcode_detector/adapters/azure/handler.py`; Create `tests/test_handler_pdf_errors.py`.
**AC:** A PDF with a valid header but truncated or corrupt content returns 422 `invalid_pdf`; a password-protected PDF returns 422 `encrypted_pdf`; neither returns a 5xx or any engine text. **Covers:** FR-1, AD-7 (F-4, F-5).

- Step 1 `tests/test_handler_pdf_errors.py`:
```python
import pytest
from support.contract import assert_valid
from support.http import body, call
from support.pdfgen import PdfBuilder, password_protected, truncated

pytestmark = pytest.mark.req("FR-1", "AD-7")

def _good():
    b = PdfBuilder(); b.add_page(); return b.build()

@pytest.mark.parametrize("pdf,code", [(truncated(_good()), "invalid_pdf"), (b"%PDF-1.7\n1 0 obj\n<<garbage", "invalid_pdf"),
                                      (password_protected(), "encrypted_pdf")])
def test_4xx_with_fixed_body(pdf, code, fast_settings):
    r = call(pdf, fast_settings)
    assert r.status == 422
    doc = body(r)
    assert_valid(doc)
    assert doc["error"]["code"] == code and "pdfium" not in r.body.decode().lower()
```
- Step 2 (RED): `python -m pytest tests/test_handler_pdf_errors.py -q` -> an uncaught `DetectorError` propagates out of the handler.
- Step 3 wrap the `detect` call:
```python
    try:
        result = detect(body, settings, runner_factory=runner_factory)
    except DetectorError as e:
        return error_result(e.code)
    return HttpResult(200, encode_json(to_response_dict(result)))
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(adapter): map PDF errors to 4xx`).

### M4-T12 Page limit after open

**Required skills/MCPs:** provana-tdd.
**Files:** Create `tests/test_handler_pages.py`.
**AC:** A PDF with 21 pages returns 422 `page_limit_exceeded` and processes no page; a 20-page PDF is accepted. **Covers:** AD-8, FR-1 (F-7).

- Step 1 `tests/test_handler_pages.py`:
```python
import dataclasses
import pytest
from support.http import body, call
from support.pdfgen import PdfBuilder

pytestmark = pytest.mark.req("AD-8", "FR-1")

def _pdf(n):
    b = PdfBuilder()
    for _ in range(n):
        b.add_page(width=50, height=50)
    return b.build()

def test_over_the_page_limit_is_rejected(fast_settings):
    r = call(_pdf(21), fast_settings)
    assert (r.status, body(r)["error"]["code"]) == (422, "page_limit_exceeded")

def test_at_the_limit_is_accepted(fast_settings):
    r = call(_pdf(20), dataclasses.replace(fast_settings, render_dpi=72))
    assert r.status == 200 and body(r)["page_count"] == 20
```
- Step 2 (RED): `python -m pytest tests/test_handler_pages.py -q`. The core already raises `PAGE_LIMIT_EXCEEDED` (M3-T12) and T11 maps `DetectorError`, so both tests are expected to pass at once: record this as a regression test (convention C-7); if the 20-page case is slow or fails, report the timing.
- Step 3: none expected.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test(adapter): page limit through the handler`).

### M4-T13 Catch-all: unexpected failures become `internal_error`

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Modify `src/barcode_detector/adapters/azure/handler.py`; Create `tests/test_handler_catch_all.py`.
**AC:** An unexpected exception anywhere in the handler returns 500 `internal_error` with the fixed message; the exception text, including a canary, appears neither in the body nor in any log record. **Covers:** FR-9, AD-7, AD-10 (F-14).

- Step 1 `tests/test_handler_catch_all.py`:
```python
import logging
import pytest
from support.contract import assert_valid
from support.http import body, call
from support.pdfgen import PdfBuilder

pytestmark = pytest.mark.req("FR-9", "AD-7", "AD-10")

class Boom:
    def __init__(self, *a):
        pass
    def __call__(self, pdf, settings):
        raise RuntimeError("CANARY-4f2a-secret-text")

def test_unexpected_exception_is_content_free(fast_settings, caplog):
    b = PdfBuilder(); b.add_page()
    caplog.set_level(logging.DEBUG)
    r = call(b.build(), fast_settings, runner_factory=Boom())
    assert r.status == 500
    doc = body(r)
    assert_valid(doc)
    assert doc["error"]["code"] == "internal_error" and "CANARY" not in r.body.decode()
    assert "CANARY" not in caplog.text
```
- Step 2 (RED): `python -m pytest tests/test_handler_catch_all.py -q` -> `RuntimeError: CANARY-...` propagates.
- Step 3 final form of `handle_detect` body (single `try`):
```python
def handle_detect(body, headers, settings, *, runner_factory=None, authenticate=None) -> HttpResult:
    try:
        h = {k.lower(): v for k, v in headers.items()}
        if h.get("content-type", "").split(";")[0].strip().lower() not in ("application/pdf", "application/octet-stream"):
            return error_result(ErrorCode.UNSUPPORTED_MEDIA_TYPE)
        try:
            declared = int(h["content-length"]) if "content-length" in h else None
        except ValueError:
            return error_result(ErrorCode.BAD_REQUEST)
        check_body_size(settings.limits, declared, len(body))
        if not body or b"%PDF-" not in body[:1024]:
            return error_result(ErrorCode.NOT_A_PDF)
        result = detect(body, settings, runner_factory=runner_factory)
        return HttpResult(200, encode_json(to_response_dict(result)))
    except DetectorError as e:
        return error_result(e.code)
    except Exception:
        return error_result(ErrorCode.INTERNAL_ERROR)           # raw exception text is never emitted or logged
```
- Step 4 (GREEN): passes; all handler tests stay green.
- Step 5: checkpoint (`feat(adapter): catch-all error mapping`).

### M4-T14 Authentication seam denies by default

**Required skills/MCPs:** provana-tdd; [SEC].
**Files:** Create `src/barcode_detector/adapters/azure/auth.py`; Modify `src/barcode_detector/adapters/azure/handler.py`; Create `tests/test_auth_seam.py`.
**AC:** With no explicit hook the handler returns 401 `unauthorized`; `anonymous_allowed` is true only when `dev_anonymous` is on and `bind_host` is a loopback address; presenting a function key header does not bypass the seam. **Covers:** AD-16, FR-8 (F-19).

- Step 1 `tests/test_auth_seam.py`:
```python
import dataclasses
import pytest
from barcode_detector.adapters.azure.auth import anonymous_allowed, authenticate
from barcode_detector.adapters.azure.handler import handle_detect
from support.pdfgen import not_a_pdf

pytestmark = pytest.mark.req("AD-16", "FR-8")
H = {"Content-Type": "application/pdf"}

@pytest.mark.parametrize("dev,host,expected", [(True, "127.0.0.1", True), (True, "localhost", True), (True, "::1", True),
                                               (True, "0.0.0.0", False), (True, "", False), (False, "127.0.0.1", False)])
def test_anonymous_only_in_dev_mode_on_loopback(fast_settings, dev, host, expected):
    s = dataclasses.replace(fast_settings, dev_anonymous=dev, bind_host=host)
    assert anonymous_allowed(s) is expected and authenticate(H, s) is expected

def test_default_handler_denies(fast_settings):
    r = handle_detect(not_a_pdf(), {**H, "x-functions-key": "anything"}, fast_settings)
    assert r.status == 401

def test_dev_loopback_reaches_the_next_check(fast_settings):
    s = dataclasses.replace(fast_settings, dev_anonymous=True, bind_host="127.0.0.1")
    assert handle_detect(not_a_pdf(), H, s).status == 422
```
- Step 2 (RED): `python -m pytest tests/test_auth_seam.py -q` -> `ModuleNotFoundError: ...adapters.azure.auth`.
- Step 3 `adapters/azure/auth.py`:
```python
LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})


def anonymous_allowed(settings) -> bool:
    return bool(settings.dev_anonymous) and settings.bind_host in LOOPBACK


def authenticate(headers, settings) -> bool:
    """Default deny. The scheme (function key, Entra ID or other) is decided at the deployment gate (OQ-4)."""
    return anonymous_allowed(settings)
```
in `handler.py` import it, change the signature default `authenticate=authenticate`, and as the first statement inside the `try`: `if not authenticate(headers, settings): return error_result(ErrorCode.UNAUTHORIZED)` (the helper `call` in `tests/support/http.py` already passes `allow_all`).
- Step 4 (GREEN): passes; run the whole `tests/test_handler_*.py` set to confirm the helper keeps them green.
- Step 5: checkpoint (`feat(adapter): default-deny authentication seam`).

### M4-T15 `function_app.py`: v2 route, function-level auth unless dev mode

**Required skills/MCPs:** provana-tdd; [AZ] (Microsoft Learn docs only; no Azure resource operations, CON-5); [SEC].
**Files:** Create `src/barcode_detector/adapters/azure/app.py`, `function_app.py`; Modify `pyproject.toml` (add `"."` to `pythonpath`); Create `tests/test_function_app.py`.
**AC:** The app registers exactly one `POST /api/detect` route with function-level auth by default and anonymous auth only when `dev_anonymous` is on and `bind_host` is loopback; the route calls the handler and returns its status and body. **Covers:** AD-16, FR-1.

- Step 1 `tests/test_function_app.py`:
```python
import dataclasses, json
import pytest
from barcode_detector.adapters.azure.app import build_app
from barcode_detector.core.settings import Settings

pytestmark = pytest.mark.req("AD-16", "FR-1")

def _binding(settings):
    fns = build_app(settings).get_functions()
    assert len(fns) == 1
    return json.loads(fns[0].get_function_json())["bindings"][0]

def test_default_route_is_function_level_post_detect():
    b = _binding(Settings())
    assert (b["authLevel"], b["route"], [m.lower() for m in b["methods"]]) == ("function", "detect", ["post"])

def test_anonymous_only_in_dev_loopback():
    assert _binding(dataclasses.replace(Settings(), dev_anonymous=True, bind_host="127.0.0.1"))["authLevel"] == "anonymous"
    assert _binding(dataclasses.replace(Settings(), dev_anonymous=True, bind_host="0.0.0.0"))["authLevel"] == "function"

def test_entry_module_exposes_the_app():
    import function_app
    assert function_app.app.get_functions()
```
(`get_function_json` and the binding keys are the expected shape of the azure-functions v2 programming model; if the library exposes the binding differently, adjust only the `_binding` helper and record the real attribute in the checkpoint message.)
- Step 2 (RED): `python -m pytest tests/test_function_app.py -q` -> `ModuleNotFoundError: ...adapters.azure.app`.
- Step 3 `adapters/azure/app.py`:
```python
import azure.functions as func

from barcode_detector.adapters.azure.auth import anonymous_allowed
from barcode_detector.adapters.azure.handler import handle_detect
from barcode_detector.core.settings import Settings


def build_app(settings: Settings | None = None) -> func.FunctionApp:
    s = settings or Settings.from_env()
    level = func.AuthLevel.ANONYMOUS if anonymous_allowed(s) else func.AuthLevel.FUNCTION
    app = func.FunctionApp(http_auth_level=level)

    @app.route(route="detect", methods=["POST"])
    def detect(req: func.HttpRequest) -> func.HttpResponse:
        r = handle_detect(req.get_body(), dict(req.headers), s)
        return func.HttpResponse(r.body, status_code=r.status, mimetype=r.content_type)

    return app
```
`function_app.py` (repository root): `from barcode_detector.adapters.azure.app import build_app` then `app = build_app()`. In `pyproject.toml` set `pythonpath = ["src", "tests", "."]`.
- Step 4 (GREEN): passes. The boundary test still passes because only `app.py` imports `azure`, and it is under `adapters/`.
- Step 5: checkpoint (`feat(adapter): function app route and auth level`).

### M4-T16 `host.json` and the local settings template

**Required skills/MCPs:** provana-tdd; [AZ] (docs only); [SEC] (no secrets).
**Files:** Create `host.json`, `local.settings.sample.json`, `tests/test_host_config.py`.
**AC:** `host.json` sets `functionTimeout` below 230 s and above the request deadline, request concurrency 1, host log level Warning, and no Application Insights block; `local.settings.sample.json` carries no secret-shaped value and enables dev-anonymous mode off by default. **Covers:** AD-8, AD-18, FR-11, FR-1.

- Step 1 `tests/test_host_config.py`:
```python
import json, pathlib, re
import pytest
from barcode_detector.core.limits import Limits

pytestmark = pytest.mark.req("AD-8", "AD-18", "FR-11", "FR-1")
ROOT = pathlib.Path(__file__).resolve().parents[1]
HOST = json.loads((ROOT / "host.json").read_text(encoding="utf-8"))

def _seconds(hhmmss):
    h, m, s = (int(x) for x in hhmmss.split(":"))
    return h * 3600 + m * 60 + s

def test_timeout_is_between_deadline_and_platform_ceiling():
    assert Limits().request_deadline_s < _seconds(HOST["functionTimeout"]) < 230

def test_one_request_at_a_time_and_quiet_logging():
    assert HOST["extensions"]["http"]["maxConcurrentRequests"] == 1
    assert HOST["logging"]["logLevel"]["default"] == "Warning"
    assert "applicationInsights" not in HOST.get("logging", {})

def test_local_settings_template_is_secret_free():
    s = json.loads((ROOT / "local.settings.sample.json").read_text(encoding="utf-8"))
    values = s["Values"]
    assert s["IsEncrypted"] is False and values["BD_DEV_ANONYMOUS"] == "0"
    text = json.dumps(s)
    assert not re.search(r"AccountKey|SharedAccessSignature|Password|Secret|InstrumentationKey|Bearer", text, re.I)
```
- Step 2 (RED): `python -m pytest tests/test_host_config.py -q` -> `FileNotFoundError: host.json`.
- Step 3 `host.json` (values must equal what DR-012 recorded; the numbers below are the plan-time proposal):
```json
{
  "version": "2.0",
  "functionTimeout": "00:03:30",
  "logging": {"logLevel": {"default": "Warning", "Function": "Information"}},
  "extensions": {"http": {"maxConcurrentRequests": 1}}
}
```
`local.settings.sample.json` (copy to the git-ignored `local.settings.json` to run locally):
```json
{
  "IsEncrypted": false,
  "Values": {
    "FUNCTIONS_WORKER_RUNTIME": "python",
    "AzureWebJobsStorage": "",
    "FUNCTIONS_WORKER_PROCESS_COUNT": "1",
    "PYTHON_THREADPOOL_THREAD_COUNT": "1",
    "BD_DEV_ANONYMOUS": "0",
    "BD_BIND_HOST": ""
  }
}
```
If DR-011/DR-012 showed that a body-size setting or a storage value is needed, add it here (non-secret) and extend the test.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`chore(adapter): host.json and local settings template`).
