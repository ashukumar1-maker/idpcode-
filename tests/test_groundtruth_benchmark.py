import json

import pytest

from barcode_detector import groundtruth as gtm
from barcode_detector.benchmark import match, score

DID = "a" * 64


def _item(x, y, w, h, t="qr", prov="proposed_confirmed"):
    return {"type": t, "polygon_pt": [[x, y], [x + w, y], [x + w, y + h], [x, y + h]], "provenance": prov}


def _gt(items, reviewed=True):
    return {"gt_schema_version": 1, "doc_id": DID, "pages": [
        {"page": 1, "width_pt": 522, "height_pt": 1008, "reviewed": reviewed, "items": items}]}


def test_labels_reject_any_text_field_or_bad_shape():
    bad = _item(1, 1, 10, 10) | {"text": "SECRET"}
    with pytest.raises(ValueError):
        gtm.clean_gt(_gt([bad]))
    with pytest.raises(ValueError):
        gtm.clean_gt(_gt([_item(1, 1, 10, 10, prov="nope")]))
    with pytest.raises(ValueError):
        gtm.clean_gt({**_gt([]), "doc_id": "../../etc/passwd"})
    with pytest.raises(ValueError):
        gtm.clean_item({"type": "qr", "polygon_pt": [[0, 0]] * 3, "provenance": "operator_added"})


def test_labels_roundtrip_and_path_is_the_hash(tmp_path):
    p = gtm.save(tmp_path, _gt([_item(10, 10, 50, 50)]))
    assert p.name == DID + ".json" and DID not in p.read_text()[:0]
    loaded = gtm.load(tmp_path, DID)
    assert loaded["pages"][0]["items"][0]["bbox_pt"]["width"] == 50
    assert "text" not in json.dumps(loaded)
    with pytest.raises(ValueError):
        gtm.path_for(tmp_path, "../x")


def _det(x, y, w, h, t="qr", decoded=True):
    return {"type": t, "bbox_pt": {"x": x, "y": y, "width": w, "height": h}, "decoded": decoded}


def test_matching_is_one_to_one_and_class_aware():
    gt = gtm.clean_gt(_gt([_item(10, 10, 50, 50), _item(200, 200, 50, 50, "other")]))["pages"][0]["items"]
    dets = [_det(10, 10, 50, 50), _det(11, 11, 50, 50), _det(200, 200, 50, 50, "qr")]  # duplicate + wrong class
    pairs, fp, fn = match(dets, gt)
    assert len(pairs) == 1 and len(fp) == 2 and len(fn) == 1


def test_score_reports_recall_precision_and_tightness():
    gt = gtm.clean_gt(_gt([_item(10, 10, 50, 50), _item(100, 100, 40, 40)]))
    res = {"pages": [{"page": 1, "status": "ok", "elapsed_s": 1.0, "detections": [
        _det(10, 10, 50, 50), _det(300, 300, 20, 20, decoded=False)]}]}
    r = score({DID: res}, {DID: gt})
    assert (r["tp"], r["fp"], r["fn"]) == (1, 1, 1)
    assert r["recall"] == 0.5 and r["precision"] == 0.5 and r["share_iou_at_least_target"] == 1.0
    assert r["pass"]["recall"] is False and r["false_detections_per_page"] == 1.0


def test_unreviewed_pages_are_not_scored():
    gt = gtm.clean_gt(_gt([_item(10, 10, 50, 50)], reviewed=False))
    r = score({DID: {"pages": [{"page": 1, "status": "ok", "detections": []}]}}, {DID: gt})
    assert r["reviewed_pages"] == 0 and r["recall"] is None
