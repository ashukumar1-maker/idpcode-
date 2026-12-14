# M6 — Ground Truth model and benchmark

**Part of:** `docs/plan/plan-index.md`. **Depends on:** M3 (core detect), M5 (isolated runner). **Blocks:** M7 (the UI writes this Ground Truth model), M8.

**Goal.** Build the shared Ground Truth model (coordinates, type and provenance only), the benchmark configuration, matching, metrics (SM-1 to SM-4, SM-7, SM-C1 to SM-C3), the report and the CLI. Automated tests use a synthetic corpus with known ground truth. The Sample Set is touched only by the human operator running the CLI locally (runbook task M6-T19); no agent or automated test opens a Sample Set PDF.

**Exit criteria.** The Ground Truth schema has no text field and rejects one; matching and metrics reproduce hand-computed values; the synthetic corpus benchmark meets the targets and is deterministic; the benchmark fails on any non-`ok` page; the CLI and report never contain decoded text or file names.

**Execution notes.**
- All matching and target parameters live in one versioned benchmark config; the plan-time values are provisional starting points for OQ-7, set by the owner before any sign-off.
- Pages are 1-based in the API and 0-based `page_index` in Ground Truth files; the conversion is `page - 1` and is tested.
- The benchmark imports only the `core` public API and the `groundtruth` package. It disables the deadline by setting `request_deadline_s` to infinity in a copy of the settings.
- `other` is not part of the synthetic corpus (its box depends on font layout); FR-7 is covered by M3-T07 to T10 and by operator runs on born-digital samples.

---

### M6-T01 Ground Truth JSON Schema

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `schemas/ground_truth.schema.json`, `tests/test_gt_schema.py`.
**AC:** The schema is valid, accepts a document with items of each provenance, and rejects any extra property (a `text` field in particular), a bad `doc_id`, a missing provenance and an unknown type; its type enum equals the response schema's. **Covers:** FR-14, AD-14.

- Step 1 `tests/test_gt_schema.py`:
```python
import copy, json, pathlib
import jsonschema, pytest

pytestmark = pytest.mark.req("FR-14", "AD-14")
ROOT = pathlib.Path(__file__).resolve().parents[1]
GT = json.loads((ROOT / "schemas" / "ground_truth.schema.json").read_text(encoding="utf-8")) if (ROOT / "schemas" / "ground_truth.schema.json").exists() else None
RESP = json.loads((ROOT / "schemas" / "response.schema.json").read_text(encoding="utf-8"))

def _doc():
    item = {"type": "datamatrix", "polygon_pt": [[0, 0], [10, 0], [10, 10], [0, 10]], "bbox_pt": [0, 0, 10, 10], "provenance": "proposed_confirmed"}
    return {"gt_schema_version": "1.0", "doc_id": "a" * 64, "detector_schema_version": "1.0", "config_hash": "b" * 64,
            "pages": [{"page_index": 0, "width_pt": 522.0, "height_pt": 1008.0, "reviewed": True, "items": [item]}]}

def _errors(doc):
    return list(jsonschema.Draft202012Validator(GT).iter_errors(doc))

def test_schema_is_valid_and_accepts_a_good_document():
    assert GT is not None
    jsonschema.Draft202012Validator.check_schema(GT)
    assert _errors(_doc()) == []
    for prov in ("proposed_corrected", "operator_added"):
        d = _doc(); d["pages"][0]["items"][0]["provenance"] = prov
        assert _errors(d) == []

@pytest.mark.parametrize("mutate", [
    lambda d: d["pages"][0]["items"][0].update(text="CANARY"),               # no text field exists
    lambda d: d["pages"][0].update(image="x"),
    lambda d: d.update(doc_id="not-a-hash"),
    lambda d: d["pages"][0]["items"][0].pop("provenance"),
    lambda d: d["pages"][0]["items"][0].update(type="qrcode"),
    lambda d: d["pages"][0]["items"][0].update(provenance="guess"),
    lambda d: d["pages"][0].update(page_index=-1),
])
def test_bad_documents_are_rejected(mutate):
    d = _doc(); mutate(d)
    assert _errors(d)

def test_type_enum_matches_the_response_schema():
    assert set(GT["$defs"]["type"]["enum"]) == set(RESP["$defs"]["type"]["enum"])
```
- Step 2 (RED): `python -m pytest tests/test_gt_schema.py -q` -> `assert GT is not None` fails.
- Step 3 `schemas/ground_truth.schema.json`:
```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:provana:barcode-detector:ground-truth",
  "title": "Barcode Detector ground truth (coordinates and type only)",
  "type": "object", "additionalProperties": false,
  "required": ["gt_schema_version", "doc_id", "detector_schema_version", "config_hash", "pages"],
  "properties": {
    "gt_schema_version": {"const": "1.0"},
    "doc_id": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
    "detector_schema_version": {"type": "string", "minLength": 1},
    "config_hash": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
    "pages": {"type": "array", "items": {"$ref": "#/$defs/page"}}
  },
  "$defs": {
    "type": {"enum": ["qr", "microqr", "rmqr", "datamatrix", "aztec", "pdf417", "maxicode", "code128", "code39", "code93",
                      "codabar", "itf", "ean8", "ean13", "upca", "upce", "databar", "databar_expanded", "databar_limited",
                      "dxfilmedge", "unknown", "other"]},
    "point": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
    "item": {
      "type": "object", "additionalProperties": false, "required": ["type", "polygon_pt", "bbox_pt", "provenance"],
      "properties": {
        "type": {"$ref": "#/$defs/type"},
        "polygon_pt": {"type": "array", "items": {"$ref": "#/$defs/point"}, "minItems": 4, "maxItems": 4},
        "bbox_pt": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4},
        "provenance": {"enum": ["proposed_confirmed", "proposed_corrected", "operator_added"]}
      }
    },
    "page": {
      "type": "object", "additionalProperties": false, "required": ["page_index", "width_pt", "height_pt", "reviewed", "items"],
      "properties": {
        "page_index": {"type": "integer", "minimum": 0},
        "width_pt": {"type": "number", "exclusiveMinimum": 0}, "height_pt": {"type": "number", "exclusiveMinimum": 0},
        "reviewed": {"type": "boolean"},
        "items": {"type": "array", "items": {"$ref": "#/$defs/item"}}
      }
    }
  }
}
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(groundtruth): ground truth schema`).

### M6-T02 Ground Truth model, provenance and content-hash ids

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `src/barcode_detector/groundtruth/__init__.py` (empty), `src/barcode_detector/groundtruth/model.py`, `tests/test_gt_model.py`.
**AC:** `doc_id` is the SHA-256 of the PDF bytes; `GtItem` validates type, a 4-point polygon, an enclosing box and provenance; `to_dict` and `from_dict` round-trip and the output validates against the schema. **Covers:** FR-14, AD-14.

- Step 1 `tests/test_gt_model.py`:
```python
import hashlib, json, pathlib
import jsonschema, pytest
from barcode_detector.groundtruth.model import GroundTruth, GtItem, GtPage, Provenance, doc_id, from_dict, to_dict

pytestmark = pytest.mark.req("FR-14", "AD-14")
SCHEMA = json.loads((pathlib.Path(__file__).resolve().parents[1] / "schemas" / "ground_truth.schema.json").read_text(encoding="utf-8"))
POLY = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))

def _gt():
    item = GtItem("datamatrix", POLY, (0.0, 0.0, 10.0, 10.0), Provenance.OPERATOR_ADDED)
    return GroundTruth(doc_id(b"abc"), "1.0", "c" * 64, (GtPage(0, 522.0, 1008.0, True, (item,)),))

def test_doc_id_is_a_content_hash():
    assert doc_id(b"abc") == hashlib.sha256(b"abc").hexdigest()

def test_round_trip_and_schema():
    d = to_dict(_gt())
    jsonschema.Draft202012Validator(SCHEMA).validate(d)
    assert from_dict(d) == _gt()

@pytest.mark.parametrize("kw", [dict(type="qrcode"), dict(polygon_pt=POLY[:3]), dict(bbox_pt=(2.0, 2.0, 8.0, 8.0))])
def test_item_validation(kw):
    base = dict(type="qr", polygon_pt=POLY, bbox_pt=(0.0, 0.0, 10.0, 10.0), provenance=Provenance.OPERATOR_ADDED)
    with pytest.raises(ValueError):
        GtItem(**{**base, **kw})
```
- Step 2 (RED): `python -m pytest tests/test_gt_model.py -q` -> `ModuleNotFoundError`.
- Step 3 `groundtruth/model.py` (imports only `core.models` types):
```python
import hashlib
from dataclasses import dataclass
from enum import Enum

from barcode_detector.core.models import OTHER_TYPE, SCHEMA_VERSION, Symbology

GT_SCHEMA_VERSION = "1.0"
_TYPES = {s.value for s in Symbology} | {OTHER_TYPE}


class Provenance(str, Enum):
    PROPOSED_CONFIRMED = "proposed_confirmed"
    PROPOSED_CORRECTED = "proposed_corrected"
    OPERATOR_ADDED = "operator_added"


def doc_id(pdf_bytes: bytes) -> str:
    return hashlib.sha256(pdf_bytes).hexdigest()


@dataclass(frozen=True)
class GtItem:
    type: str
    polygon_pt: tuple
    bbox_pt: tuple
    provenance: Provenance

    def __post_init__(self):
        if self.type not in _TYPES:
            raise ValueError("unknown type")
        if len(self.polygon_pt) != 4:
            raise ValueError("a polygon has exactly 4 points")
        xs, ys = [p[0] for p in self.polygon_pt], [p[1] for p in self.polygon_pt]
        x0, y0, x1, y1 = self.bbox_pt
        if min(xs) < x0 - 1e-6 or max(xs) > x1 + 1e-6 or min(ys) < y0 - 1e-6 or max(ys) > y1 + 1e-6:
            raise ValueError("bbox must enclose the polygon")


@dataclass(frozen=True)
class GtPage:
    page_index: int
    width_pt: float
    height_pt: float
    reviewed: bool
    items: tuple


@dataclass(frozen=True)
class GroundTruth:
    doc_id: str
    detector_schema_version: str
    config_hash: str
    pages: tuple
    gt_schema_version: str = GT_SCHEMA_VERSION


def to_dict(gt: GroundTruth) -> dict:
    return {"gt_schema_version": gt.gt_schema_version, "doc_id": gt.doc_id, "detector_schema_version": gt.detector_schema_version,
            "config_hash": gt.config_hash,
            "pages": [{"page_index": p.page_index, "width_pt": p.width_pt, "height_pt": p.height_pt, "reviewed": p.reviewed,
                       "items": [{"type": i.type, "polygon_pt": [list(q) for q in i.polygon_pt], "bbox_pt": list(i.bbox_pt),
                                  "provenance": i.provenance.value} for i in p.items]} for p in gt.pages]}


def from_dict(d: dict) -> GroundTruth:
    pages = tuple(GtPage(p["page_index"], p["width_pt"], p["height_pt"], p["reviewed"],
                         tuple(GtItem(i["type"], tuple(tuple(q) for q in i["polygon_pt"]), tuple(i["bbox_pt"]), Provenance(i["provenance"]))
                               for i in p["items"])) for p in d["pages"])
    return GroundTruth(d["doc_id"], d["detector_schema_version"], d["config_hash"], pages, d["gt_schema_version"])
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(groundtruth): model and content-hash ids`).

### M6-T03 Ground Truth reader and writer with schema validation

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `src/barcode_detector/groundtruth/io.py`, `tests/test_gt_io.py`.
**AC:** `write_gt` validates against the schema, writes `<doc_id>.json` in a directory and refuses ids that are not 64 lowercase hex; `read_gt` reloads it; a payload with a `text` field is rejected and nothing is written. **Covers:** FR-14, AD-13, AD-14.

- Step 1 `tests/test_gt_io.py`:
```python
import pytest
from barcode_detector.groundtruth.io import GtInvalid, read_gt, write_gt, write_gt_dict
from barcode_detector.groundtruth.model import GroundTruth, GtItem, GtPage, Provenance, to_dict

pytestmark = pytest.mark.req("FR-14", "AD-13", "AD-14")
POLY = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))

def _gt(did="a" * 64):
    return GroundTruth(did, "1.0", "c" * 64, (GtPage(0, 100.0, 100.0, True, (GtItem("qr", POLY, (0.0, 0.0, 10.0, 10.0), Provenance.OPERATOR_ADDED),)),))

def test_write_then_read(tmp_path):
    write_gt(_gt(), tmp_path)
    assert (tmp_path / ("a" * 64 + ".json")).exists()
    assert read_gt(tmp_path, "a" * 64) == _gt()

@pytest.mark.parametrize("bad", ["../x", "A" * 64, "a" * 63, "a" * 64 + "/..", ""])
def test_bad_ids_are_refused(tmp_path, bad):
    with pytest.raises(GtInvalid):
        read_gt(tmp_path, bad)
    with pytest.raises(GtInvalid):
        write_gt(_gt(bad), tmp_path)
    assert list(tmp_path.iterdir()) == []

def test_a_text_field_is_rejected_and_nothing_is_written(tmp_path):
    d = to_dict(_gt())
    d["pages"][0]["items"][0]["text"] = "CANARY-leak"
    with pytest.raises(GtInvalid) as e:
        write_gt_dict(d, tmp_path)
    assert "CANARY" not in str(e.value) and list(tmp_path.iterdir()) == []
```
- Step 2 (RED): `python -m pytest tests/test_gt_io.py -q` -> `ModuleNotFoundError: ...groundtruth.io`.
- Step 3 `groundtruth/io.py`:
```python
import json, pathlib, re

import jsonschema

from barcode_detector.groundtruth.model import GroundTruth, from_dict, to_dict

_ID = re.compile(r"^[0-9a-f]{64}$")
_SCHEMA = json.loads((pathlib.Path(__file__).resolve().parents[3] / "schemas" / "ground_truth.schema.json").read_text(encoding="utf-8"))


class GtInvalid(ValueError):
    """Message is fixed text only; payload values are never echoed."""


def _path(directory, did: str) -> pathlib.Path:
    if not isinstance(did, str) or not _ID.fullmatch(did):
        raise GtInvalid("invalid document id")
    base = pathlib.Path(directory).resolve()
    p = (base / f"{did}.json").resolve()
    if p.parent != base:
        raise GtInvalid("invalid document id")
    return p


def write_gt_dict(d: dict, directory) -> pathlib.Path:
    path = _path(directory, d.get("doc_id"))
    if next(jsonschema.Draft202012Validator(_SCHEMA).iter_errors(d), None) is not None:
        raise GtInvalid("ground truth does not match the schema")
    path.write_text(json.dumps(d, sort_keys=True, indent=1), encoding="utf-8")
    return path


def write_gt(gt: GroundTruth, directory) -> pathlib.Path:
    return write_gt_dict(to_dict(gt), directory)


def read_gt(directory, did: str) -> GroundTruth:
    p = _path(directory, did)
    d = json.loads(p.read_text(encoding="utf-8"))
    if next(jsonschema.Draft202012Validator(_SCHEMA).iter_errors(d), None) is not None:
        raise GtInvalid("ground truth does not match the schema")
    return from_dict(d)
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(groundtruth): validated reader and writer`).

### M6-T04 Manifest and git-ignored data locations

**Required skills/MCPs:** provana-tdd; [PII] (the manifest maps hashes to local paths and is itself sensitive).
**Files:** Create `src/barcode_detector/groundtruth/manifest.py`, `tests/test_manifest.py`.
**AC:** `require_ignored_location` accepts a path outside the repository or under `ground-truth/`, `benchmark-output/`, `data/` or `Sample data/` inside it, and rejects any other repository path; `load_manifest` returns id-to-path pairs only for 64-hex ids. **Covers:** AD-11, AD-14, FR-14.

- Step 1 `tests/test_manifest.py`:
```python
import json
import pytest
from barcode_detector.groundtruth.manifest import load_manifest, require_ignored_location

pytestmark = pytest.mark.req("AD-11", "AD-14", "FR-14")

def test_locations(tmp_path):
    repo = tmp_path / "repo"
    for rel in ("ground-truth/x", "benchmark-output/y", "data/z", "Sample data/w"):
        require_ignored_location(repo / rel, repo)
    require_ignored_location(tmp_path / "elsewhere" / "q", repo)               # outside the repository
    for rel in ("src/x", "docs/y", "manifest.json", "tests/t"):
        with pytest.raises(ValueError):
            require_ignored_location(repo / rel, repo)

def test_manifest_loads_only_valid_ids(tmp_path):
    f = tmp_path / "manifest.json"
    f.write_text(json.dumps({"a" * 64: "C:/somewhere/a.pdf"}), encoding="utf-8")
    assert load_manifest(f) == {"a" * 64: "C:/somewhere/a.pdf"}
    f.write_text(json.dumps({"nothex": "p"}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_manifest(f)
```
- Step 2 (RED): `python -m pytest tests/test_manifest.py -q` -> `ModuleNotFoundError`.
- Step 3 `groundtruth/manifest.py`:
```python
import json, pathlib, re

_ID = re.compile(r"^[0-9a-f]{64}$")
IGNORED_DIRS = ("ground-truth", "benchmark-output", "data", "Sample data")


def require_ignored_location(path, repo_root) -> None:
    p, root = pathlib.Path(path).resolve(), pathlib.Path(repo_root).resolve()
    if p != root and root not in p.parents:
        return                                                       # outside the repository
    rel = p.relative_to(root).parts
    if not (rel and rel[0] in IGNORED_DIRS):
        raise ValueError("data location must be outside the repository or under a git-ignored directory")


def load_manifest(path) -> dict:
    data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not all(_ID.fullmatch(k) and isinstance(v, str) for k, v in data.items()):
        raise ValueError("invalid manifest")
    return data
```
- Step 4 (GREEN): passes. (Settings data locations are checked with this function by the CLI, M6-T16.)
- Step 5: checkpoint (`feat(groundtruth): manifest and ignored locations`).

### M6-T05 Benchmark configuration

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/benchmark/__init__.py` (empty), `src/barcode_detector/benchmark/config.py`, `src/barcode_detector/benchmark/config.v1.json`, `tests/test_benchmark_config.py`.
**AC:** One frozen, versioned config holds matching and target parameters; the JSON file equals the defaults; invalid modes are rejected; `dup_iou_threshold` below `fusion_iou_threshold` is rejected by `check_against`. **Covers:** AD-14, OQ-7, FR-15.

- Step 1 `tests/test_benchmark_config.py`:
```python
import dataclasses, pathlib
import pytest
from barcode_detector.benchmark.config import BenchmarkConfig, check_against
from barcode_detector.core.settings import Settings

pytestmark = pytest.mark.req("AD-14", "OQ-7", "FR-15")
FILE = pathlib.Path(__file__).resolve().parents[1] / "src" / "barcode_detector" / "benchmark" / "config.v1.json"

def test_json_file_equals_defaults():
    assert BenchmarkConfig.from_json(FILE) == BenchmarkConfig()
    assert BenchmarkConfig().recall_target == 0.98 and BenchmarkConfig().precision_target == 0.95 and BenchmarkConfig().iou_target == 0.85

def test_invalid_values_are_rejected(tmp_path):
    for kw in (dict(iou_target_mode="median"), dict(type_agreement="loose"), dict(match_iou_threshold=1.5)):
        with pytest.raises(ValueError):
            BenchmarkConfig(**kw)
    f = tmp_path / "c.json"; f.write_text('{"unknown_key": 1}', encoding="utf-8")
    with pytest.raises(ValueError):
        BenchmarkConfig.from_json(f)

def test_duplicate_threshold_must_not_be_below_fusion_threshold():
    check_against(BenchmarkConfig(), Settings())
    with pytest.raises(ValueError):
        check_against(dataclasses.replace(BenchmarkConfig(), dup_iou_threshold=0.3), Settings())
```
- Step 2 (RED): `python -m pytest tests/test_benchmark_config.py -q` -> `ModuleNotFoundError`.
- Step 3 `benchmark/config.py`:
```python
import dataclasses, json, pathlib
from dataclasses import dataclass


@dataclass(frozen=True)
class BenchmarkConfig:
    version: str = "1"
    match_iou_threshold: float = 0.5        # provisional, OQ-7
    one_to_one: bool = True
    iou_target_mode: str = "per_pair_min"   # "per_pair_min" or "mean" (PRD SM-3 assumption AS-15)
    dup_iou_threshold: float = 0.5
    type_agreement: str = "class"           # "class": barcode vs other; "strict": identical type values
    recall_target: float = 0.98
    precision_target: float = 0.95
    iou_target: float = 0.85
    circular_flag_share: float = 0.9        # confirmed-unchanged share above which a manual re-check is recommended (SM-C3)

    def __post_init__(self):
        if self.iou_target_mode not in ("per_pair_min", "mean") or self.type_agreement not in ("class", "strict"):
            raise ValueError("invalid benchmark mode")
        if not (0.0 < self.match_iou_threshold <= 1.0 and 0.0 < self.dup_iou_threshold <= 1.0):
            raise ValueError("invalid threshold")

    @classmethod
    def from_json(cls, path) -> "BenchmarkConfig":
        data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        unknown = set(data) - {f.name for f in dataclasses.fields(cls)}
        if unknown:
            raise ValueError("unknown benchmark config keys")
        return cls(**data)


def check_against(cfg: BenchmarkConfig, settings) -> None:
    if cfg.dup_iou_threshold < settings.fusion_iou_threshold:
        raise ValueError("dup_iou_threshold must be at least fusion_iou_threshold")
```
`config.v1.json`: `{"version": "1", "match_iou_threshold": 0.5, "one_to_one": true, "iou_target_mode": "per_pair_min", "dup_iou_threshold": 0.5, "type_agreement": "class", "recall_target": 0.98, "precision_target": 0.95, "iou_target": 0.85, "circular_flag_share": 0.9}`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(benchmark): versioned config`).

### M6-T06 Matcher: IoU threshold, one-to-one greedy, type agreement

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/benchmark/matcher.py`, `tests/test_matcher.py`.
**AC:** A detection matches a ground-truth item when IoU >= `match_iou_threshold` and types agree per `type_agreement`; in one-to-one mode the highest-IoU pairs win with a deterministic tie-break and each side is used once; in many-to-one mode every detection matches its best item. **Covers:** FR-15, SM-3, OQ-7.

- Step 1 `tests/test_matcher.py`:
```python
import dataclasses
import pytest
from barcode_detector.benchmark.config import BenchmarkConfig
from barcode_detector.benchmark.matcher import Box, match

pytestmark = pytest.mark.req("FR-15", "SM-3", "OQ-7")
CFG = BenchmarkConfig()

def test_exact_match_and_threshold():
    r = match([Box("qr", (0, 0, 10, 10))], [Box("qr", (0, 0, 10, 10))], CFG)
    assert r.pairs == [(0, 0, 1.0)] and r.unmatched_dets == [] and r.unmatched_gts == []
    r = match([Box("qr", (0, 0, 10, 10))], [Box("qr", (8, 0, 18, 10))], CFG)           # IoU 0.11
    assert r.pairs == [] and r.unmatched_dets == [0] and r.unmatched_gts == [0]

def test_one_to_one_prefers_the_better_overlap_and_uses_each_item_once():
    gts = [Box("qr", (0, 0, 10, 10))]
    dets = [Box("qr", (1, 0, 11, 10)), Box("qr", (0, 0, 10, 10))]
    r = match(dets, gts, CFG)
    assert r.pairs == [(1, 0, 1.0)] and r.unmatched_dets == [0]

def test_many_to_one_mode_matches_every_detection():
    cfg = dataclasses.replace(CFG, one_to_one=False)
    r = match([Box("qr", (1, 0, 11, 10)), Box("qr", (0, 0, 10, 10))], [Box("qr", (0, 0, 10, 10))], cfg)
    assert sorted(p[0] for p in r.pairs) == [0, 1] and r.unmatched_dets == [] and r.unmatched_gts == []

def test_type_agreement_modes():
    unk, dm = Box("unknown", (0, 0, 10, 10)), Box("datamatrix", (0, 0, 10, 10))
    assert match([unk], [dm], CFG).pairs                                               # class mode: both are barcodes
    assert not match([Box("other", (0, 0, 10, 10))], [Box("qr", (0, 0, 10, 10))], CFG).pairs
    assert not match([unk], [dm], dataclasses.replace(CFG, type_agreement="strict")).pairs

def test_ties_are_broken_by_index():
    gts = [Box("qr", (0, 0, 10, 10)), Box("qr", (0, 0, 10, 10))]
    assert match([Box("qr", (0, 0, 10, 10))], gts, CFG).pairs == [(0, 0, 1.0)]
```
- Step 2 (RED): `python -m pytest tests/test_matcher.py -q` -> `ModuleNotFoundError`.
- Step 3 `benchmark/matcher.py`:
```python
from dataclasses import dataclass, field

from barcode_detector.core import geometry


@dataclass(frozen=True)
class Box:
    type: str
    bbox: tuple
    decoded: bool = False


@dataclass
class MatchResult:
    pairs: list = field(default_factory=list)            # (det index, gt index, iou)
    unmatched_dets: list = field(default_factory=list)
    unmatched_gts: list = field(default_factory=list)


def _agree(a: Box, b: Box, mode: str) -> bool:
    return a.type == b.type if mode == "strict" else (a.type == "other") == (b.type == "other")


def match(dets, gts, cfg) -> MatchResult:
    cands = []
    for i, d in enumerate(dets):
        for j, g in enumerate(gts):
            v = geometry.iou_bbox(d.bbox, g.bbox)
            if v >= cfg.match_iou_threshold and _agree(d, g, cfg.type_agreement):
                cands.append((-v, i, j))
    cands.sort()
    pairs, used_d, used_g = [], set(), set()
    for neg, i, j in cands:
        if i in used_d or (cfg.one_to_one and j in used_g):
            continue
        pairs.append((i, j, -neg))
        used_d.add(i)
        used_g.add(j)
    return MatchResult(sorted(pairs), [i for i in range(len(dets)) if i not in used_d], [j for j in range(len(gts)) if j not in used_g])
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(benchmark): matcher`).

### M6-T07 Metrics: recall, precision, IoU summary, per-type counts

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/benchmark/metrics.py`, `tests/test_metrics.py`.
**AC:** For hand-built pages, `evaluate` returns overall and per-type recall and precision, the IoU summary (count, mean, min, median), and ground-truth counts per type; a zero denominator gives `None`, not 1.0. **Covers:** FR-15, SM-1, SM-2, SM-3.

- Step 1 `tests/test_metrics.py`:
```python
import pytest
from barcode_detector.benchmark.config import BenchmarkConfig
from barcode_detector.benchmark.matcher import Box
from barcode_detector.benchmark.metrics import GtBox, PageEval, evaluate

pytestmark = pytest.mark.req("FR-15", "SM-1", "SM-2", "SM-3")

def _pages():
    return [
        PageEval("p1", "born_digital", (Box("qr", (0, 0, 10, 10), True), Box("datamatrix", (50, 50, 60, 60), True), Box("qr", (90, 90, 99, 99))),
                 (GtBox("qr", (0, 0, 10, 10), "proposed_confirmed"), GtBox("datamatrix", (50, 50, 60, 60), "operator_added"),
                  GtBox("code128", (200, 200, 260, 220), "operator_added"))),
        PageEval("p2", "scanned", (), (GtBox("qr", (0, 0, 10, 10), "operator_added"),)),
    ]

def test_totals_and_per_type():
    m = evaluate(_pages(), BenchmarkConfig())
    t = m["totals"]
    assert (t["gt"], t["det"], t["matched"]) == (4, 3, 2)
    assert t["recall"] == pytest.approx(0.5) and t["precision"] == pytest.approx(2 / 3)
    assert m["gt_counts"] == {"qr": 2, "datamatrix": 1, "code128": 1}
    assert m["by_type"]["qr"]["recall"] == pytest.approx(0.5) and m["by_type"]["code128"]["recall"] == 0.0
    assert m["by_type"]["qr"]["precision"] == pytest.approx(0.5)
    assert m["iou"]["count"] == 2 and m["iou"]["min"] == 1.0 and m["iou"]["mean"] == 1.0

def test_zero_denominators_are_none_not_perfect():
    m = evaluate([PageEval("p", "born_digital", (), ())], BenchmarkConfig())
    assert m["totals"]["recall"] is None and m["totals"]["precision"] is None and m["iou"]["mean"] is None

def test_page_kind_split():
    m = evaluate(_pages(), BenchmarkConfig())
    assert m["by_page_kind"]["scanned"]["totals"]["gt"] == 1 and m["by_page_kind"]["born_digital"]["totals"]["gt"] == 3
```
- Step 2 (RED): `python -m pytest tests/test_metrics.py -q` -> `ModuleNotFoundError`.
- Step 3 `benchmark/metrics.py`:
```python
import statistics
from collections import defaultdict
from dataclasses import dataclass

from barcode_detector.benchmark.matcher import Box, match


@dataclass(frozen=True)
class GtBox:
    type: str
    bbox: tuple
    provenance: str


@dataclass(frozen=True)
class PageEval:
    key: str                  # content-hash based page key, never a file name
    page_kind: str            # "born_digital" (other_lines checked) or "scanned" (not_available)
    dets: tuple               # tuple[Box]
    gts: tuple                # tuple[GtBox]


def _ratio(n, d):
    return None if d == 0 else n / d


def _summary(pages, cfg) -> dict:
    gt = det = matched_det = matched_gt = 0
    by = defaultdict(lambda: {"gt": 0, "matched_gt": 0, "det": 0, "matched_det": 0})
    ious = []
    for p in pages:
        r = match(p.dets, [Box(g.type, g.bbox) for g in p.gts], cfg)
        md, mg = {i for i, _, _ in r.pairs}, {j for _, j, _ in r.pairs}
        gt, det, matched_det, matched_gt = gt + len(p.gts), det + len(p.dets), matched_det + len(md), matched_gt + len(mg)
        ious += [v for _, _, v in r.pairs]
        for j, g in enumerate(p.gts):
            by[g.type]["gt"] += 1
            by[g.type]["matched_gt"] += int(j in mg)
        for i, d in enumerate(p.dets):
            by[d.type]["det"] += 1
            by[d.type]["matched_det"] += int(i in md)
    return {"gt": gt, "det": det, "matched": matched_det, "recall": _ratio(matched_gt, gt),
            "precision": _ratio(matched_det, det), "ious": ious, "by": by}


_TOTAL_KEYS = ("gt", "det", "matched", "recall", "precision")


def evaluate(pages, cfg) -> dict:
    s = _summary(pages, cfg)
    ious = s["ious"]
    by_type = {t: {"gt": v["gt"], "matched_gt": v["matched_gt"], "recall": _ratio(v["matched_gt"], v["gt"]),
                   "det": v["det"], "matched_det": v["matched_det"], "precision": _ratio(v["matched_det"], v["det"])}
               for t, v in sorted(s["by"].items())}
    kinds = sorted({p.page_kind for p in pages})
    return {"totals": {k: s[k] for k in _TOTAL_KEYS},
            "iou": {"count": len(ious), "mean": statistics.fmean(ious) if ious else None,
                    "min": min(ious) if ious else None, "median": statistics.median(ious) if ious else None},
            "by_type": by_type, "gt_counts": {t: v["gt"] for t, v in by_type.items() if v["gt"]},
            "by_page_kind": {k: {"pages": sum(p.page_kind == k for p in pages),
                                 "totals": {x: _summary([p for p in pages if p.page_kind == k], cfg)[x] for x in _TOTAL_KEYS}}
                             for k in kinds}}
```
(`matched` counts matched detections; in one-to-one mode it equals the number of matched ground-truth items.)
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(benchmark): recall, precision, IoU, per-type counts`).

### M6-T08 Target pass/fail and the IoU target mode

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/benchmark/metrics.py`; Create `tests/test_metrics_targets.py`.
**AC:** `targets(metrics, cfg)` reports pass/fail per target; the IoU target uses the minimum in `per_pair_min` mode and the mean in `mean` mode; any `None` metric yields `None` (no data), not a pass; `all_pass` requires every target to be a real `True`. **Covers:** FR-15, SM-1, SM-2, SM-3.

- Step 1 `tests/test_metrics_targets.py`:
```python
import dataclasses
import pytest
from barcode_detector.benchmark.config import BenchmarkConfig
from barcode_detector.benchmark.metrics import targets

pytestmark = pytest.mark.req("FR-15", "SM-1", "SM-2", "SM-3")

def _m(recall, precision, iou_min, iou_mean):
    return {"totals": {"recall": recall, "precision": precision}, "iou": {"min": iou_min, "mean": iou_mean}}

def test_pass_and_fail():
    t = targets(_m(0.99, 0.96, 0.86, 0.95), BenchmarkConfig())
    assert t == {"recall": True, "precision": True, "iou": True, "all_pass": True}
    t = targets(_m(0.97, 0.96, 0.86, 0.95), BenchmarkConfig())
    assert t["recall"] is False and t["all_pass"] is False

def test_iou_mode():
    m = _m(1.0, 1.0, 0.80, 0.90)
    assert targets(m, BenchmarkConfig())["iou"] is False
    assert targets(m, dataclasses.replace(BenchmarkConfig(), iou_target_mode="mean"))["iou"] is True

def test_no_data_is_not_a_pass():
    t = targets(_m(None, 1.0, None, None), BenchmarkConfig())
    assert t["recall"] is None and t["iou"] is None and t["all_pass"] is False
```
- Step 2 (RED): `python -m pytest tests/test_metrics_targets.py -q` -> `ImportError: cannot import name 'targets'`.
- Step 3 append to `metrics.py`:
```python
def targets(m: dict, cfg) -> dict:
    def ge(v, t):
        return None if v is None else v >= t
    iou_v = m["iou"]["min"] if cfg.iou_target_mode == "per_pair_min" else m["iou"]["mean"]
    out = {"recall": ge(m["totals"]["recall"], cfg.recall_target), "precision": ge(m["totals"]["precision"], cfg.precision_target),
           "iou": ge(iou_v, cfg.iou_target)}
    out["all_pass"] = all(v is True for v in out.values())
    return out
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(benchmark): target evaluation`).

### M6-T09 Duplicate detections (SM-4)

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/benchmark/metrics.py`; Create `tests/test_metrics_duplicates.py`.
**AC:** `count_duplicates` counts detection pairs on one page whose IoU is at least `dup_iou_threshold` and whose types agree; far-apart or low-IoU pairs are not counted. **Covers:** FR-4, FR-15, SM-4.

- Step 1 `tests/test_metrics_duplicates.py`:
```python
import pytest
from barcode_detector.benchmark.config import BenchmarkConfig
from barcode_detector.benchmark.matcher import Box
from barcode_detector.benchmark.metrics import PageEval, count_duplicates

pytestmark = pytest.mark.req("FR-4", "FR-15", "SM-4")

def test_pairs_at_or_over_the_threshold_are_duplicates():
    # A and B overlap with IoU 0.818 (duplicate); A and D 0.25 and B and D 0.333 (distinct); C is far away
    p = PageEval("p", "born_digital", (Box("qr", (0, 0, 10, 10)), Box("qr", (1, 0, 11, 10)), Box("qr", (100, 100, 110, 110)),
                                       Box("qr", (6, 0, 16, 10))), ())
    assert count_duplicates([p], BenchmarkConfig()) == 1

def test_none_when_distinct():
    p = PageEval("p", "born_digital", (Box("qr", (0, 0, 10, 10)), Box("qr", (50, 0, 60, 10))), ())
    assert count_duplicates([p], BenchmarkConfig()) == 0
```
- Step 2 (RED): `python -m pytest tests/test_metrics_duplicates.py -q` -> `ImportError: cannot import name 'count_duplicates'`.
- Step 3 append to `metrics.py` (add `from barcode_detector.core import geometry`):
```python
def count_duplicates(pages, cfg) -> int:
    n = 0
    for p in pages:
        for i in range(len(p.dets)):
            for j in range(i + 1, len(p.dets)):
                a, b = p.dets[i], p.dets[j]
                same = a.type == b.type if cfg.type_agreement == "strict" else (a.type == "other") == (b.type == "other")
                if same and geometry.iou_bbox(a.bbox, b.bbox) >= cfg.dup_iou_threshold:
                    n += 1
    return n
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(benchmark): duplicate count`).

### M6-T10 Counter-metrics SM-7, SM-C1 and SM-C3

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/benchmark/metrics.py`; Create `tests/test_metrics_counter.py`.
**AC:** `counter_metrics` returns the located share of ground-truth barcodes and the number located-but-undecoded (SM-7), false detections per page overall and per page kind (SM-C1), and the provenance shares with a re-check flag above `circular_flag_share` (SM-C3). **Covers:** FR-5, FR-14, FR-15, SM-7, SM-C1, SM-C3.

- Step 1 `tests/test_metrics_counter.py`:
```python
import pytest
from barcode_detector.benchmark.config import BenchmarkConfig
from barcode_detector.benchmark.matcher import Box
from barcode_detector.benchmark.metrics import GtBox, PageEval, counter_metrics

pytestmark = pytest.mark.req("FR-5", "FR-14", "FR-15", "SM-7", "SM-C1", "SM-C3")

def _pages():
    return [PageEval("a", "born_digital",
                     (Box("qr", (0, 0, 10, 10), True), Box("unknown", (50, 50, 60, 60), False), Box("qr", (90, 90, 99, 99), True)),
                     (GtBox("qr", (0, 0, 10, 10), "proposed_confirmed"), GtBox("datamatrix", (50, 50, 60, 60), "proposed_confirmed"),
                      GtBox("code128", (200, 200, 260, 220), "operator_added"))),
            PageEval("b", "scanned", (), ())]

def test_sm7_sm_c1_sm_c3():
    c = counter_metrics(_pages(), BenchmarkConfig())
    assert c["sm7"] == {"located_share": pytest.approx(2 / 3), "undecoded_located": 1}
    assert c["sm_c1"]["false_per_page"] == pytest.approx(0.5) and c["sm_c1"]["by_page_kind"]["born_digital"] == pytest.approx(1.0)
    assert c["sm_c3"]["shares"]["proposed_confirmed"] == pytest.approx(2 / 3)
    assert c["sm_c3"]["recheck_recommended"] is False

def test_recheck_flag_when_most_labels_are_confirmed_unchanged():
    pages = [PageEval("a", "born_digital", (), tuple(GtBox("qr", (i, 0, i + 1, 1), "proposed_confirmed") for i in range(10)))]
    assert counter_metrics(pages, BenchmarkConfig())["sm_c3"]["recheck_recommended"] is True      # 100% > 0.9
```
- Step 2 (RED): `python -m pytest tests/test_metrics_counter.py -q` -> `ImportError: cannot import name 'counter_metrics'`.
- Step 3 append to `metrics.py`:
```python
def counter_metrics(pages, cfg) -> dict:
    gt_barcodes = located = undec = false_total = 0
    false_by_kind, pages_by_kind, prov = defaultdict(int), defaultdict(int), defaultdict(int)
    for p in pages:
        r = match(p.dets, [Box(g.type, g.bbox) for g in p.gts], cfg)
        md = {i for i, _, _ in r.pairs}
        mg = {j for _, j, _ in r.pairs}
        pages_by_kind[p.page_kind] += 1
        false_n = len(p.dets) - len(md)
        false_total += false_n
        false_by_kind[p.page_kind] += false_n
        for j, g in enumerate(p.gts):
            prov[g.provenance] += 1
            if g.type != "other":
                gt_barcodes += 1
                located += j in mg
        undec += sum(1 for i, j, _ in r.pairs if not p.dets[i].decoded and p.gts[j].type != "other")
    total_items = sum(prov.values())
    shares = {k: (v / total_items) for k, v in sorted(prov.items())} if total_items else {}
    return {"sm7": {"located_share": _ratio(located, gt_barcodes), "undecoded_located": undec},
            "sm_c1": {"false_per_page": _ratio(false_total, len(pages)),
                      "by_page_kind": {k: _ratio(false_by_kind[k], n) for k, n in sorted(pages_by_kind.items())}},
            "sm_c3": {"shares": shares, "recheck_recommended": shares.get("proposed_confirmed", 0.0) > cfg.circular_flag_share}}
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(benchmark): SM-7, SM-C1, SM-C3`).

### M6-T11 Timing and memory metrics (SM-C2)

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/benchmark/metrics.py`; Create `tests/test_metrics_timing.py`.
**AC:** `timing_metrics` returns the nearest-rank p95 of per-page duration and the maximum peak memory from `PageRecord`s, per page kind is not required; it returns `None` values for no records. **Covers:** SM-C2, FR-15.

- Step 1 `tests/test_metrics_timing.py`:
```python
import pytest
from barcode_detector.benchmark.metrics import timing_metrics
from barcode_detector.core.models import PageStatus
from barcode_detector.core.telemetry import PageRecord, new_request_id

pytestmark = pytest.mark.req("SM-C2", "FR-15")

def _rec(ms, mem):
    return PageRecord(new_request_id(), 1, PageStatus.OK, ms, mem, 0, 0, 0)

def test_nearest_rank_p95_and_peak():
    recs = [_rec(ms, 100 + ms) for ms in range(1, 21)]          # 20 pages: p95 -> 19th value
    t = timing_metrics(recs)
    assert t == {"pages": 20, "p95_ms_per_page": 19, "peak_mem_mb_max": 120}

def test_empty():
    assert timing_metrics([]) == {"pages": 0, "p95_ms_per_page": None, "peak_mem_mb_max": None}
```
- Step 2 (RED): `python -m pytest tests/test_metrics_timing.py -q` -> `ImportError`.
- Step 3 append to `metrics.py`:
```python
import math


def timing_metrics(records) -> dict:
    if not records:
        return {"pages": 0, "p95_ms_per_page": None, "peak_mem_mb_max": None}
    d = sorted(r.duration_ms for r in records)
    return {"pages": len(records), "p95_ms_per_page": d[math.ceil(0.95 * len(d)) - 1],
            "peak_mem_mb_max": max(r.peak_mem_mb for r in records)}
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(benchmark): timing metrics`).

### M6-T12 Report: coordinates, counts and metrics only

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `src/barcode_detector/benchmark/report.py`, `tests/test_report.py`.
**AC:** `build_report` assembles metrics, targets, duplicates, counter metrics, timing, the benchmark config, the detector config hash and `schema_version`, with document counts and content-hash page keys only; `render_text` prints fixed lines; neither holds a file name or decoded text, and a timing section is separable for determinism checks. **Covers:** FR-15, FR-9, AD-14.

- Step 1 `tests/test_report.py`:
```python
import json
import pytest
from barcode_detector.benchmark.config import BenchmarkConfig
from barcode_detector.benchmark.matcher import Box
from barcode_detector.benchmark.metrics import GtBox, PageEval
from barcode_detector.benchmark.report import build_report, render_text

pytestmark = pytest.mark.req("FR-15", "FR-9", "AD-14")

def _pages():
    return [PageEval("a" * 12 + ":0", "born_digital", (Box("qr", (0, 0, 10, 10), True),), (GtBox("qr", (0, 0, 10, 10), "operator_added"),))]

def test_report_sections_and_content_free_text():
    rep = build_report(_pages(), BenchmarkConfig(), config_hash="c" * 64, schema_version="1.0", documents=1, records=[])
    assert {"benchmark_config", "detector_config_hash", "schema_version", "documents", "pages", "metrics", "targets", "duplicates",
            "counter_metrics", "timing"} <= set(rep)
    assert rep["metrics"]["totals"]["recall"] == 1.0 and rep["targets"]["all_pass"] is True and rep["duplicates"] == 0
    text = render_text(rep)
    assert "recall" in text and "precision" in text and "PASS" in text
    json.dumps(rep)                                           # serialisable

def test_text_reports_failing_targets():
    rep = build_report([PageEval("k", "born_digital", (), (GtBox("qr", (0, 0, 10, 10), "operator_added"),))], BenchmarkConfig(),
                       config_hash="c" * 64, schema_version="1.0", documents=1, records=[])
    assert "FAIL" in render_text(rep) and rep["targets"]["all_pass"] is False
```
- Step 2 (RED): `python -m pytest tests/test_report.py -q` -> `ModuleNotFoundError`.
- Step 3 `benchmark/report.py`:
```python
import dataclasses

from barcode_detector.benchmark.metrics import counter_metrics, count_duplicates, evaluate, targets, timing_metrics


def build_report(pages, cfg, *, config_hash, schema_version, documents, records) -> dict:
    m = evaluate(pages, cfg)
    return {"benchmark_config": dataclasses.asdict(cfg), "detector_config_hash": config_hash, "schema_version": schema_version,
            "documents": documents, "pages": len(pages), "metrics": m, "targets": targets(m, cfg),
            "duplicates": count_duplicates(pages, cfg), "counter_metrics": counter_metrics(pages, cfg),
            "timing": timing_metrics(records)}


def _fmt(v):
    return "n/a" if v is None else f"{v:.4f}"


def _flag(v):
    return "n/a" if v is None else ("PASS" if v else "FAIL")


def render_text(rep: dict) -> str:
    t, tg = rep["metrics"]["totals"], rep["targets"]
    lines = [f"documents={rep['documents']} pages={rep['pages']} config={rep['detector_config_hash'][:12]}",
             f"recall={_fmt(t['recall'])} {_flag(tg['recall'])}", f"precision={_fmt(t['precision'])} {_flag(tg['precision'])}",
             f"iou_min={_fmt(rep['metrics']['iou']['min'])} iou_mean={_fmt(rep['metrics']['iou']['mean'])} {_flag(tg['iou'])}",
             f"duplicates={rep['duplicates']}", f"overall={'PASS' if tg['all_pass'] else 'FAIL'}"]
    lines += [f"gt[{k}]={v}" for k, v in sorted(rep["metrics"]["gt_counts"].items())]
    return "\n".join(lines)
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(benchmark): report`).

### M6-T13 Synthetic corpus with known ground truth

**Required skills/MCPs:** provana-tdd; [PII-NONE] (synthetic only).
**Files:** Create `tests/support/corpus.py`, `tests/test_corpus.py`.
**AC:** `build_corpus` yields documents (PDF bytes plus `GroundTruth`) covering several symbologies, a rotated and cropped page, an image-embedded code and a scanned page; each Ground Truth validates against the schema, its id is the PDF's SHA-256, and its boxes equal the placements. **Covers:** AD-17, OQ-11, FR-14.

- Step 1 `tests/test_corpus.py`:
```python
import json, pathlib
import jsonschema, pytest
from barcode_detector.groundtruth.model import doc_id, to_dict
from support.corpus import build_corpus

pytestmark = pytest.mark.req("AD-17", "OQ-11", "FR-14")
SCHEMA = json.loads((pathlib.Path(__file__).resolve().parents[1] / "schemas" / "ground_truth.schema.json").read_text(encoding="utf-8"))

def test_corpus_shape_and_ground_truth_validity():
    docs = build_corpus()
    assert len(docs) >= 4
    types = {i.type for pdf, gt in docs for p in gt.pages for i in p.items}
    assert {"qr", "datamatrix", "code128", "pdf417"} <= types
    for pdf, gt in docs:
        assert gt.doc_id == doc_id(pdf)
        jsonschema.Draft202012Validator(SCHEMA).validate(to_dict(gt))
        assert all(p.reviewed for p in gt.pages)
```
- Step 2 (RED): `python -m pytest tests/test_corpus.py -q` -> `ModuleNotFoundError: support.corpus`.
- Step 3 `tests/support/corpus.py`:
```python
from barcode_detector.core.models import SCHEMA_VERSION
from barcode_detector.groundtruth.model import GroundTruth, GtItem, GtPage, Provenance, doc_id
from support.pdfgen import PdfBuilder, draw_code, draw_code_image, scanned_page

CFG_HASH = "0" * 64


def _item(placed):
    x0, y0, x1, y1 = placed.bbox_pt
    return GtItem(placed.kind, ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), (x0, y0, x1, y1), Provenance.OPERATOR_ADDED)


def build_corpus():
    out = []

    def finish(builder, pages_items):
        pdf = builder.build()
        pages = tuple(GtPage(i, pg.frame().width_pt, pg.frame().height_pt, True, tuple(_item(p) for p in items))
                      for i, (pg, items) in enumerate(pages_items))
        out.append((pdf, GroundTruth(doc_id(pdf), SCHEMA_VERSION, CFG_HASH, pages)))

    b = PdfBuilder()                                                           # doc 1: two pages, four symbologies
    p1 = b.add_page(width=240, height=240)
    p2 = b.add_page(width=240, height=240)
    finish(b, [(p1, [draw_code(p1, "qr", "CORP-QR-1", (20, 20, 100, 100)), draw_code(p1, "datamatrix", "CORP-DM-1", (140, 40, 200, 100))]),
               (p2, [draw_code(p2, "code128", "CORP-C128", (20, 40, 200, 80)), draw_code(p2, "pdf417", "CORP-P417", (20, 120, 200, 180))])])
    b = PdfBuilder()                                                           # doc 2: rotated, cropped page
    p = b.add_page(width=240, height=240, rotate=90, cropbox=(10.0, 10.0, 230.0, 200.0))
    finish(b, [(p, [draw_code(p, "qr", "CORP-ROT-1", (30, 30, 110, 110))])])
    b = PdfBuilder()                                                           # doc 3: image-embedded code
    p = b.add_page(width=240, height=240)
    finish(b, [(p, [draw_code_image(p, "datamatrix", "CORP-IMG-1", (40, 40, 100, 100))])])
    b = PdfBuilder()                                                           # doc 4: scanned page
    p = scanned_page(b, [("qr", "CORP-SCAN-1", (40, 40, 120, 120))])
    from support.pdfgen import Placed
    finish(b, [(p, [Placed("qr", "CORP-SCAN-1", (40, 40, 120, 120))])])
    return out
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: synthetic corpus with ground truth`).

### M6-T14 Benchmark runner: isolated detection, no deadline, fail on non-`ok`

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `src/barcode_detector/benchmark/runner.py`, `tests/test_benchmark_run.py`.
**AC:** Running the synthetic corpus through `detect` gives recall 1.0, precision 1.0, IoU minimum >= 0.85 and zero duplicates (targets pass); the run uses an infinite request deadline; any page whose status is not `ok` raises `BenchmarkError` and no report is produced; GT pages not marked reviewed are skipped and counted. **Covers:** FR-15, AD-6, AD-14 (F-24), SM-1 to SM-4.

- Step 1 `tests/test_benchmark_run.py`:
```python
import dataclasses
import pytest
from barcode_detector.benchmark.config import BenchmarkConfig
from barcode_detector.benchmark.runner import BenchmarkError, run_benchmark
from barcode_detector.core.models import OtherLines, PageResult, PageStatus
from barcode_detector.core.page_pipeline import PageOutcome
from support.corpus import build_corpus

pytestmark = pytest.mark.req("FR-15", "AD-6", "AD-14", "SM-1", "SM-2", "SM-3", "SM-4")

def test_corpus_meets_the_targets(fast_settings):
    rep = run_benchmark(build_corpus(), dataclasses.replace(fast_settings, render_dpi=200), BenchmarkConfig())
    m = rep["metrics"]
    assert m["totals"]["recall"] == 1.0 and m["totals"]["precision"] == 1.0 and rep["duplicates"] == 0
    assert m["iou"]["min"] >= 0.85 and rep["targets"]["all_pass"] is True
    assert rep["documents"] == 4 and rep["timing"]["pages"] == rep["pages"] == 5
    assert set(m["by_page_kind"]) == {"born_digital", "scanned"}

class _Failing:
    page_count = 1
    def __call__(self, pdf, settings): return self
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def page(self, i, deadline=None):
        return PageOutcome(PageResult(page=1, status=PageStatus.NOT_PROCESSED))

def test_a_non_ok_page_fails_the_run(fast_settings):
    with pytest.raises(BenchmarkError):
        run_benchmark(build_corpus()[:1], fast_settings, BenchmarkConfig(), runner_factory=_Failing())
```
- Step 2 (RED): `python -m pytest tests/test_benchmark_run.py -q` -> `ModuleNotFoundError: ...benchmark.runner`.
- Step 3 `benchmark/runner.py`:
```python
import dataclasses

from barcode_detector.benchmark.config import BenchmarkConfig, check_against
from barcode_detector.benchmark.matcher import Box
from barcode_detector.benchmark.metrics import GtBox, PageEval
from barcode_detector.benchmark.report import build_report
from barcode_detector.core import detect
from barcode_detector.core.models import OtherLines, PageStatus, SCHEMA_VERSION


class BenchmarkError(Exception):
    """Fixed text only."""


def run_benchmark(docs, settings, cfg: BenchmarkConfig, runner_factory=None) -> dict:
    check_against(cfg, settings)
    s = dataclasses.replace(settings, limits=dataclasses.replace(settings.limits, request_deadline_s=float("inf")))
    evals, records, n_docs = [], [], 0
    for pdf, gt in docs:
        n_docs += 1
        result = detect(pdf, s, runner_factory=runner_factory, on_page_record=records.append)
        if any(p.status is not PageStatus.OK for p in result.pages):
            raise BenchmarkError("a page was not processed ok")
        if result.page_count != len(gt.pages):
            raise BenchmarkError("page count differs from the ground truth")
        for page in result.pages:
            gp = gt.pages[page.page - 1]                                   # API pages are 1-based, Ground Truth page_index is 0-based
            if not gp.reviewed:
                continue
            kind = "born_digital" if page.other_lines is OtherLines.CHECKED else "scanned"
            dets = tuple(Box(d.type_value, d.bbox_pt, d.decoded) for d in page.detections)
            gts = tuple(GtBox(i.type, i.bbox_pt, i.provenance.value) for i in gp.items)
            evals.append(PageEval(f"{gt.doc_id[:12]}:{gp.page_index}", kind, dets, gts))
    return build_report(evals, cfg, config_hash=s.config_hash(), schema_version=SCHEMA_VERSION, documents=n_docs, records=records)
```
The skipped-unreviewed count is added to the report in the CLI task.
- Step 4 (GREEN): passes. If recall or precision on the synthetic corpus is below 1.0, that is a detector defect (a code missed or an extra detection): report the page and type, never loosen the test.
- Step 5: checkpoint (`feat(benchmark): runner`).

### M6-T15 Benchmark determinism

**Required skills/MCPs:** provana-tdd.
**Files:** Create `tests/test_benchmark_determinism.py`.
**AC:** Two runs on unchanged code and data produce identical reports once the `timing` section is removed. **Covers:** FR-15, AD-6, SM-4.

- Step 1 `tests/test_benchmark_determinism.py`:
```python
import copy, dataclasses
import pytest
from barcode_detector.benchmark.config import BenchmarkConfig
from barcode_detector.benchmark.runner import run_benchmark
from support.corpus import build_corpus

pytestmark = pytest.mark.req("FR-15", "AD-6", "SM-4")

def _strip(rep):
    r = copy.deepcopy(rep)
    r.pop("timing")
    return r

def test_two_runs_are_identical(fast_settings):
    s = dataclasses.replace(fast_settings, render_dpi=200)
    assert _strip(run_benchmark(build_corpus(), s, BenchmarkConfig())) == _strip(run_benchmark(build_corpus(), s, BenchmarkConfig()))
```
- Step 2 (RED): `python -m pytest tests/test_benchmark_determinism.py -q`. A characterisation test of AD-6 over the runner (convention C-7): it passes at once when all upstream tasks are correct; a failure points at nondeterminism (dict ordering, floating-point, thread use) to fix.
- Step 3: only if needed.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: benchmark determinism`).

### M6-T16 Benchmark CLI, content-free output, `real_data` skip reporting

**Required skills/MCPs:** provana-tdd; [PII]; [SEC] (data locations must be git-ignored paths).
**Files:** Create `src/barcode_detector/benchmark/cli.py`, `src/barcode_detector/benchmark/__main__.py`, `tests/test_benchmark_cli.py`, `tests/test_benchmark_real.py`.
**AC:** The CLI reads the sample directory, ground-truth directory, manifest and output directory from the environment (never arguments or constants), refuses locations inside the repository that are not git-ignored, verifies each PDF against its manifest hash, writes `report-<config hash prefix>.json` to the output directory, prints only fixed content-free lines, and exits 0 (targets met), 1 (targets not met), 2 (run error) or 3 (configuration error); the `real_data` test skips when the sample directory is absent and the run summary reports the skip count. **Covers:** FR-15, FR-9, AD-11, AD-17 (F-23).

- Step 1 `tests/test_benchmark_cli.py`:
```python
import json
import pytest
from barcode_detector.benchmark.cli import main
from barcode_detector.groundtruth.io import write_gt
from support.corpus import build_corpus

pytestmark = pytest.mark.req("FR-15", "FR-9", "AD-11")

def _env(tmp_path, corpus):
    sample, gt_dir, out = tmp_path / "samples", tmp_path / "gt", tmp_path / "out"
    for d in (sample, gt_dir, out):
        d.mkdir()
    manifest = {}
    for n, (pdf, gt) in enumerate(corpus):
        path = sample / f"synthetic-{n}.pdf"
        path.write_bytes(pdf)
        manifest[gt.doc_id] = str(path)
        write_gt(gt, gt_dir)
    mf = tmp_path / "manifest.json"
    mf.write_text(json.dumps(manifest), encoding="utf-8")
    return {"BD_SAMPLE_DIR": str(sample), "BD_GROUND_TRUTH_DIR": str(gt_dir), "BD_MANIFEST_PATH": str(mf), "BD_BENCHMARK_OUT_DIR": str(out),
            "BD_ISOLATION": "inprocess", "BD_RENDER_DPI": "200"}

def test_success_run_writes_a_report_and_prints_fixed_lines(tmp_path, capsys):
    env = _env(tmp_path, build_corpus())
    assert main([], env) == 0
    out = capsys.readouterr().out
    assert "overall=PASS" in out and "synthetic" not in out and "samples" not in out          # no file or directory names
    (rep,) = list((tmp_path / "out").glob("report-*.json"))
    assert json.loads(rep.read_text(encoding="utf-8"))["targets"]["all_pass"] is True

def test_configuration_errors_exit_3(tmp_path, capsys):
    assert main([], {}) == 3
    env = _env(tmp_path, build_corpus()[:1])
    del env["BD_MANIFEST_PATH"]
    assert main([], env) == 3

def test_hash_mismatch_is_a_configuration_error(tmp_path):
    corpus = build_corpus()[:1]
    env = _env(tmp_path, corpus)
    (tmp_path / "samples" / "synthetic-0.pdf").write_bytes(b"%PDF-1.7 tampered")
    assert main([], env) == 3
```
`tests/test_benchmark_real.py`:
```python
import pytest
from barcode_detector.benchmark.cli import main

pytestmark = [pytest.mark.req("FR-15", "AD-17"), pytest.mark.real_data]

def test_operator_run_on_the_configured_sample_set():
    code = main([])                       # environment only; prints content-free lines
    assert code in (0, 1)                 # 1 means targets not met, which is a finding, not a test failure
```
- Step 2 (RED): `python -m pytest tests/test_benchmark_cli.py -q` -> `ModuleNotFoundError: ...benchmark.cli`.
- Step 3 `benchmark/cli.py`:
```python
import json, os, pathlib

from barcode_detector.benchmark.config import BenchmarkConfig
from barcode_detector.benchmark.report import render_text
from barcode_detector.benchmark.runner import BenchmarkError, run_benchmark
from barcode_detector.core.settings import Settings
from barcode_detector.groundtruth.io import GtInvalid, read_gt
from barcode_detector.groundtruth.manifest import load_manifest, require_ignored_location
from barcode_detector.groundtruth.model import doc_id

REPO = pathlib.Path(__file__).resolve().parents[3]
CONFIG = pathlib.Path(__file__).with_name("config.v1.json")


def main(argv=None, env=None) -> int:
    env = os.environ if env is None else env
    try:
        s = Settings.from_env(env)
        if None in (s.sample_dir, s.ground_truth_dir, s.manifest_path, s.benchmark_out_dir):
            print("configuration: sample, ground-truth, manifest and output locations are required")
            return 3
        for loc in (s.sample_dir, s.ground_truth_dir, s.manifest_path, s.benchmark_out_dir):
            require_ignored_location(loc, REPO)
        manifest = load_manifest(s.manifest_path)
        docs = []
        for did, path in sorted(manifest.items()):
            data = pathlib.Path(path).read_bytes()
            if doc_id(data) != did:
                print("configuration: a manifest entry does not match its file hash")
                return 3
            docs.append((data, read_gt(s.ground_truth_dir, did)))
        cfg = BenchmarkConfig.from_json(CONFIG)
    except (ValueError, OSError, GtInvalid, KeyError):
        print("configuration: invalid settings, manifest or ground truth")
        return 3
    try:
        rep = run_benchmark(docs, s, cfg)
    except BenchmarkError:
        print("run: a page was not processed ok; no report written")
        return 2
    out = pathlib.Path(s.benchmark_out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"report-{rep['detector_config_hash'][:12]}.json").write_text(json.dumps(rep, sort_keys=True, indent=1), encoding="utf-8")
    print(render_text(rep))
    return 0 if rep["targets"]["all_pass"] else 1
```
`benchmark/__main__.py`: `import sys` then `from barcode_detector.benchmark.cli import main` and `sys.exit(main(sys.argv[1:]))`.
Note: `BD_ISOLATION` is parsed by `Settings.from_env` like any other field. Per-page skip counts for unreviewed pages are added to the report by extending `run_benchmark` to return `unreviewed_pages` (add a field to the report dict and one assertion to `test_benchmark_run.py`) in this same task if any GT page is unreviewed.
- Step 4 (GREEN): `python -m pytest tests/test_benchmark_cli.py tests/test_benchmark_real.py -q` passes; the real-data test is reported as skipped and the last line of the run shows `real_data skipped: 1` (convention from M1-T21). The CLI file is on the free-form-output allow-list from M1-T14.
- Step 5: checkpoint (`feat(benchmark): CLI`).

### M6-T17 Canary through the benchmark

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `tests/test_benchmark_canary.py`.
**AC:** A synthetic corpus whose codes decode to a canary, run through the CLI, leaves no occurrence of the canary in stdout, stderr, the report file or any file in the output directory, while the run reports matched detections (positive control). **Covers:** FR-9, SM-5, AD-10.

- Step 1 `tests/test_benchmark_canary.py`:
```python
import json
import pytest
from barcode_detector.benchmark.cli import main
from barcode_detector.groundtruth.io import write_gt
from barcode_detector.groundtruth.model import GroundTruth, GtItem, GtPage, Provenance, doc_id
from support.canary import canary_pdf, new_canary

pytestmark = pytest.mark.req("FR-9", "SM-5", "AD-10")

def test_no_canary_in_benchmark_outputs(tmp_path, capsys):
    canary = new_canary()
    pdf = canary_pdf(canary, pages=1)
    did = doc_id(pdf)
    (tmp_path / "s").mkdir(); (tmp_path / "g").mkdir(); (tmp_path / "o").mkdir()
    (tmp_path / "s" / "a.pdf").write_bytes(pdf)
    poly = ((30.0, 30.0), (110.0, 30.0), (110.0, 110.0), (30.0, 110.0))
    write_gt(GroundTruth(did, "1.0", "0" * 64, (GtPage(0, 200.0, 200.0, True, (GtItem("qr", poly, (30.0, 30.0, 110.0, 110.0), Provenance.OPERATOR_ADDED),)),)), tmp_path / "g")
    (tmp_path / "m.json").write_text(json.dumps({did: str(tmp_path / "s" / "a.pdf")}), encoding="utf-8")
    env = {"BD_SAMPLE_DIR": str(tmp_path / "s"), "BD_GROUND_TRUTH_DIR": str(tmp_path / "g"), "BD_MANIFEST_PATH": str(tmp_path / "m.json"),
           "BD_BENCHMARK_OUT_DIR": str(tmp_path / "o"), "BD_ISOLATION": "subprocess", "BD_RENDER_DPI": "150"}
    assert main([], env) == 0
    cap = capsys.readouterr()
    (rep,) = list((tmp_path / "o").glob("*.json"))
    assert json.loads(rep.read_text(encoding="utf-8"))["metrics"]["totals"]["matched"] == 1          # positive control: it was decoded and matched
    blobs = [cap.out, cap.err] + [p.read_text(encoding="utf-8") for p in (tmp_path / "o").rglob("*") if p.is_file()]
    assert all(canary not in b for b in blobs)
```
- Step 2 (RED): `python -m pytest tests/test_benchmark_canary.py -q`. A regression proof of AD-10 for the benchmark path (convention C-7); a failure identifies a leak in the report or CLI.
- Step 3: fix any leak.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: benchmark canary`).

### M6-T18 Manifest builder CLI (content hashes only)

**Required skills/MCPs:** provana-tdd; [PII]; [SEC]. Run by the human operator on the Sample Set; no agent runs it on real data.
**Files:** Create `src/barcode_detector/benchmark/manifest_cli.py`, `tests/test_manifest_cli.py`.
**AC:** `python -m barcode_detector.benchmark.manifest_cli` reads PDFs from `BD_SAMPLE_DIR`, writes `BD_MANIFEST_PATH` mapping each content hash to its local path, refuses locations that are inside the repository and not git-ignored, and prints only a document count. **Covers:** FR-14, FR-15, AD-11, AD-14.

- Step 1 `tests/test_manifest_cli.py`:
```python
import json
import pytest
from barcode_detector.benchmark.manifest_cli import main
from barcode_detector.groundtruth.model import doc_id
from support.pdfgen import PdfBuilder

pytestmark = pytest.mark.req("FR-14", "FR-15", "AD-11", "AD-14")

def test_builds_a_hash_manifest_and_prints_only_a_count(tmp_path, capsys):
    s = tmp_path / "samples"; s.mkdir()
    pdfs = []
    for i in range(2):
        b = PdfBuilder(); b.add_page(width=50 + i, height=50); pdfs.append(b.build())
        (s / f"secret-name-{i}.pdf").write_bytes(pdfs[i])
    env = {"BD_SAMPLE_DIR": str(s), "BD_MANIFEST_PATH": str(tmp_path / "manifest.json")}
    assert main([], env) == 0
    out = capsys.readouterr().out
    assert out.strip() == "manifest: 2 documents" and "secret-name" not in out
    m = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert set(m) == {doc_id(p) for p in pdfs}

def test_missing_configuration_is_exit_3(capsys):
    assert main([], {}) == 3
```
- Step 2 (RED): `python -m pytest tests/test_manifest_cli.py -q` -> `ModuleNotFoundError`.
- Step 3 `benchmark/manifest_cli.py` (its path is already on the free-form-output allow-list from M1-T14):
```python
import json, os, pathlib, sys

from barcode_detector.core.settings import Settings
from barcode_detector.groundtruth.manifest import require_ignored_location
from barcode_detector.groundtruth.model import doc_id

REPO = pathlib.Path(__file__).resolve().parents[3]


def main(argv=None, env=None) -> int:
    env = os.environ if env is None else env
    try:
        s = Settings.from_env(env)
        if s.sample_dir is None or s.manifest_path is None:
            raise ValueError("missing configuration")
        require_ignored_location(s.sample_dir, REPO)
        require_ignored_location(s.manifest_path, REPO)
        manifest = {doc_id(p.read_bytes()): str(p.resolve()) for p in sorted(pathlib.Path(s.sample_dir).iterdir())
                    if p.is_file() and p.suffix.lower() == ".pdf"}
        pathlib.Path(s.manifest_path).write_text(json.dumps(manifest, sort_keys=True, indent=1), encoding="utf-8")
    except (ValueError, OSError):
        print("configuration: invalid sample or manifest location")
        return 3
    print(f"manifest: {len(manifest)} documents")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```
- Step 4 (GREEN): passes (the free-form-output guard stays green).
- Step 5: checkpoint (`feat(benchmark): manifest builder`).

### M6-T19 Operator runbook: benchmark on the Sample Set

**Required skills/MCPs:** provana-tdd (documentation check); [PII]; this is the only place the Sample Set is used, and only by the human operator.
**Files:** Create `docs/runbook-benchmark.md`, `tests/test_runbooks.py`.
**AC:** The runbook tells the operator how to point the environment variables at a git-ignored, preferably non-synced and encrypted location, build the manifest and Ground Truth through the UI, run the CLI, read coordinates-only results, and states the safety rules (no agent views samples, no commit, results are "on the Sample Set"); a test checks that these statements are present. **Covers:** FR-15, SM-1 to SM-3, OQ-5, OQ-11.

- Step 1 `tests/test_runbooks.py`:
```python
import pathlib
import pytest

pytestmark = pytest.mark.req("FR-15", "OQ-5", "OQ-11")
DOCS = pathlib.Path(__file__).resolve().parents[1] / "docs"

def test_benchmark_runbook_has_the_safety_statements():
    t = (DOCS / "runbook-benchmark.md").read_text(encoding="utf-8")
    for needle in ("BD_SAMPLE_DIR", "BD_GROUND_TRUTH_DIR", "BD_MANIFEST_PATH", "BD_BENCHMARK_OUT_DIR", "non-synced", "Compliance",
                   "coordinates", "never commit", "on the Sample Set", "python -m barcode_detector.benchmark", "exit code"):
        assert needle in t, needle
```
- Step 2 (RED): `python -m pytest tests/test_runbooks.py -q` -> `FileNotFoundError: docs/runbook-benchmark.md`.
- Step 3 write `docs/runbook-benchmark.md` (a human document, no code in the repo): sections Purpose; Before you start (Compliance ruling on the OneDrive location, OQ-5; use a non-synced, encrypted local folder through the environment variables; never commit samples, Ground Truth, manifests or reports); Steps (1 create the folders and set `BD_SAMPLE_DIR`, `BD_GROUND_TRUTH_DIR`, `BD_MANIFEST_PATH`, `BD_BENCHMARK_OUT_DIR`; 2 build the manifest of content hashes with `python -m barcode_detector.benchmark.manifest_cli` (prints only a count); 3 review every page of all 16 files in the Validation UI, which is also how the missing 89% of pages are inspected (OQ-11); 4 run `python -m barcode_detector.benchmark`; 5 read the report: recall, precision, IoU, per-type counts, per-page-kind split, SM-7, SM-C1, SM-C3, timing); Exit codes (0 targets met, 1 not met, 2 run error, 3 configuration error); What the numbers mean ("on the Sample Set" only; thin categories shown by the per-type counts; scanned and born-digital are reported separately; `other` is measured on born-digital pages only); Tuning (settings are environment variables; changes are measured by re-running; Render DPI choice uses DR-007; OQ-7 values are the owner's).
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`docs: benchmark operator runbook`).
