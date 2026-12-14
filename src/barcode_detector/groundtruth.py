"""Ground Truth: coordinates and types only. Never decoded text, never page images, never filenames.

One JSON file per document, named by the SHA-256 of the PDF bytes.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

GT_VERSION = 1
PROVENANCE = ("proposed_confirmed", "proposed_corrected", "operator_added")
ID_RE = re.compile(r"^[0-9a-f]{64}$")


def doc_id(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _num(v, lo=-1e6, hi=1e6) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= float(v) <= hi:
        raise ValueError("bad number")
    return round(float(v), 2)


def _bbox_from_poly(poly):
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    return {"x": min(xs), "y": min(ys), "width": max(xs) - min(xs), "height": max(ys) - min(ys)}


def clean_item(item: dict) -> dict:
    """Allow-list validation: any other key (for example a text field) is rejected."""
    allowed = {"type", "polygon_pt", "bbox_pt", "provenance"}
    if set(item) - allowed:
        raise ValueError("unexpected field")
    t = item.get("type")
    if not isinstance(t, str) or not re.fullmatch(r"[a-z0-9_]{1,24}", t):
        raise ValueError("bad type")
    poly = item.get("polygon_pt")
    if not isinstance(poly, list) or len(poly) != 4 or any(not isinstance(p, list) or len(p) != 2 for p in poly):
        raise ValueError("polygon must have 4 points")
    poly = [[_num(p[0], 0, 20000), _num(p[1], 0, 20000)] for p in poly]
    prov = item.get("provenance")
    if prov not in PROVENANCE:
        raise ValueError("bad provenance")
    return {"type": t, "polygon_pt": poly, "bbox_pt": _bbox_from_poly(poly), "provenance": prov}


def clean_gt(obj: dict, expected_id: str | None = None) -> dict:
    if not isinstance(obj, dict) or set(obj) - {"gt_schema_version", "doc_id", "pages", "detector"}:
        raise ValueError("bad document")
    did = obj.get("doc_id")
    if not isinstance(did, str) or not ID_RE.match(did) or (expected_id and did != expected_id):
        raise ValueError("bad doc_id")
    pages = []
    for p in obj.get("pages", []):
        if set(p) - {"page", "width_pt", "height_pt", "reviewed", "items"}:
            raise ValueError("unexpected page field")
        if not isinstance(p.get("page"), int) or isinstance(p.get("page"), bool) or not 1 <= p["page"] <= 10000:
            raise ValueError("bad page")
        pages.append({"page": p["page"], "width_pt": _num(p.get("width_pt"), 1, 20000),
                      "height_pt": _num(p.get("height_pt"), 1, 20000), "reviewed": bool(p.get("reviewed")),
                      "items": [clean_item(i) for i in p.get("items", [])]})
    det = obj.get("detector") or {}
    return {"gt_schema_version": GT_VERSION, "doc_id": did, "pages": pages,
            "detector": {"schema_version": str(det.get("schema_version", ""))[:16]}}


def path_for(gt_dir: Path, did: str) -> Path:
    if not ID_RE.match(did):
        raise ValueError("bad doc_id")
    return Path(gt_dir) / f"{did}.json"


def save(gt_dir: Path, obj: dict) -> Path:
    obj = clean_gt(obj)
    p = path_for(gt_dir, obj["doc_id"])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1), encoding="utf-8")
    return p


def load(gt_dir: Path, did: str) -> dict | None:
    p = path_for(gt_dir, did)
    return clean_gt(json.loads(p.read_text(encoding="utf-8")), did) if p.exists() else None


def propose(did: str, result: dict) -> dict:
    """Candidate labels from detections (coordinates only, unreviewed)."""
    pages = []
    for pg in result["pages"]:
        if pg["status"] != "ok":
            continue
        pages.append({"page": pg["page"], "width_pt": pg["width_pt"], "height_pt": pg["height_pt"], "reviewed": False,
                      "items": [{"type": d["type"], "polygon_pt": d["polygon_pt"], "bbox_pt": d["bbox_pt"],
                                 "provenance": "proposed_confirmed"} for d in pg["detections"]]})
    return {"gt_schema_version": GT_VERSION, "doc_id": did, "pages": pages,
            "detector": {"schema_version": result.get("schema_version", "")}}
