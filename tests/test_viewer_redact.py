"""Viewer redaction with edited boxes (X-BD-Boxes): parsing, exactly-those-boxes burning, and the route."""
import base64
import importlib.util
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

azf = pytest.importorskip("azure.functions")
ROOT = Path(__file__).resolve().parents[1]
from barcode_detector.config import BDError, Config  # noqa: E402
from pdfgen import Page, barcode_matrix, build_pdf  # noqa: E402


def _load(name: str, file: str):
    """Load a viewer_app module without leaving viewer_app/ on sys.path (the root function_app must stay importable)."""
    saved = list(sys.path)
    try:
        sys.path.insert(0, str(ROOT / "viewer_app"))
        spec = importlib.util.spec_from_file_location(name, ROOT / "viewer_app" / file)
        mod = importlib.util.module_from_spec(spec)
        if name == "viewer_core":
            sys.modules["viewer_core"] = mod          # the viewer function_app imports it by this name
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path[:] = saved


viewer_core = _load("viewer_core", "viewer_core.py")
CFG = Config(isolate=False)


@pytest.fixture(scope="module")
def pdf():
    pg = Page()
    pg.image(barcode_matrix("QRCode", "EDIT-TEST"), 100, 300, 90, 90)
    return build_pdf([pg, Page()])


def _page_img(result, i):
    return cv2.imdecode(np.frombuffer(base64.b64decode(result["pages"][i]), np.uint8), cv2.IMREAD_GRAYSCALE)


def test_parse_boxes_formats_and_errors():
    assert viewer_core.parse_boxes(None) is None
    assert viewer_core.parse_boxes("") == [] and viewer_core.parse_boxes("none") == []
    assert viewer_core.parse_boxes("1,10,20,30.5,40;2,0,0,5,5") == [(1, 10.0, 20.0, 30.5, 40.0), (2, 0.0, 0.0, 5.0, 5.0)]
    for bad in ("1,2,3", "x,1,1,1,1", "1,1,1,0,5", "0,1,1,1,1", "1,nan,1,1,1", "1,1,1,-2,3"):
        with pytest.raises(BDError) as e:
            viewer_core.parse_boxes(bad)
        assert e.value.code == "invalid_boxes" and e.value.status == 400
    with pytest.raises(BDError):
        viewer_core.parse_boxes(";".join(["1,1,1,1,1"] * (viewer_core.MAX_BOXES + 1)))


def test_redact_burns_exactly_the_edited_boxes(pdf):
    out = viewer_core.redact(pdf, 72, CFG, boxes=[(2, 50, 60, 100, 40)])      # a box on the blank page 2 only
    assert out["redacted_boxes"] == 1
    p1, p2 = _page_img(out, 0), _page_img(out, 1)
    assert (p2[62:98, 52:148] == 0).all() and (p2[:55, :] > 200).all()         # black inside, white outside
    assert (p1[300:390, 100:190] < 128).any() and (p1[300:390, 100:190] > 128).any()   # the QR on page 1 is untouched


def test_moved_box_follows_the_edit_and_empty_list_redacts_nothing(pdf):
    moved = viewer_core.redact(pdf, 72, CFG, boxes=[(1, 300, 600, 60, 30)])
    img = _page_img(moved, 0)
    assert (img[602:628, 302:358] == 0).all()
    assert (img[300:390, 100:190] > 128).any()                                  # original QR spot not covered
    nothing = viewer_core.redact(pdf, 72, CFG, boxes=[])
    assert nothing["redacted_boxes"] == 0


def test_without_boxes_the_detections_are_still_used(pdf):
    out = viewer_core.redact(pdf, 72, CFG)
    assert out["redacted_boxes"] == 1 and (_page_img(out, 0)[305:385, 105:185] == 0).all()


def test_box_on_a_missing_page_is_refused(pdf):
    with pytest.raises(BDError) as e:
        viewer_core.redact(pdf, 72, CFG, boxes=[(3, 1, 1, 5, 5)])
    assert e.value.code == "invalid_boxes"


def test_process_returns_page_size_for_the_editor(pdf):
    p = viewer_core.process(pdf, 72, CFG)["pages"][0]
    assert p["width_pt"] == 522 and p["height_pt"] == 1008


def test_redact_route_reads_the_header(pdf, monkeypatch):
    monkeypatch.setenv("BD_ISOLATE", "0")
    fa = _load("viewer_fa_edit", "function_app.py")
    call = lambda h: fa.redact._function.get_user_function()(azf.HttpRequest(
        "POST", "/api/redact?dpi=72", body=pdf, headers={"content-type": "application/pdf", **h}))
    r = call({"x-bd-boxes": "2,10,10,20,20;2,40,40,10,10"})
    assert r.status_code == 200 and json.loads(r.get_body())["redacted_boxes"] == 2
    r = call({"x-bd-boxes": "1,1,1"})
    assert r.status_code == 400 and json.loads(r.get_body())["error"]["code"] == "invalid_boxes"
    r = call({"x-bd-boxes": "none"})
    assert r.status_code == 200 and json.loads(r.get_body())["redacted_boxes"] == 0


def test_viewer_page_has_the_box_editor():
    page = (ROOT / "viewer_app" / "static" / "viewer.html").read_text(encoding="utf-8")
    for token in ("class=\"ebox", "data-h=", "'X-BD-Boxes': boxesHeader(r)", "resetBoxes", "'Delete', 'Backspace'",
                  "PAD_PT = 1.5"):
        assert token in page, token
