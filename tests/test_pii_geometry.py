import pytest

from barcode_detector.config import Config
from barcode_detector.pii.request import parse
from barcode_detector.pipeline import detect
from pii_corpus import build_corpus
from pii_metrics import iou_xywh

CORPUS = build_corpus()
ALL_RAW = parse({"pii": ["all"], "pii_raw": ["true"]})
NAMES = ["all_types", "rotated_90", "rotated_180", "rotated_270", "cropped"]


@pytest.fixture(scope="module")
def results():
    return {n: detect(CORPUS[n].pdf, Config(isolate=False, enable_pii=True), ALL_RAW) for n in NAMES}


def _hits(page, e):
    return [m for m in page["pii"]["matches"] if m["pii_type"] == e.pii_type and m["value"].reveal() == e.value]


@pytest.mark.parametrize("name", NAMES)
def test_match_box_iou_with_generator_box_is_at_least_0_85(name, results):
    page = results[name]["pages"][0]
    worst = 1.0
    for e in CORPUS[name].expected:
        hits = _hits(page, e)
        assert hits, (name, e.pii_type)
        best = max(iou_xywh((m["bbox_pt"]["x"], m["bbox_pt"]["y"], m["bbox_pt"]["width"], m["bbox_pt"]["height"]),
                            e.box) for m in hits)
        worst = min(worst, best)
        assert best >= 0.85, (name, e.pii_type, round(best, 3))
    assert worst >= 0.85


@pytest.mark.parametrize("name", NAMES)
def test_polygon_has_4_points_inside_the_frame_and_bbox_encloses_it(name, results):
    page = results[name]["pages"][0]
    for m in page["pii"]["matches"]:
        poly, b = m["polygon_pt"], m["bbox_pt"]
        assert len(poly) == 4
        for x, y in poly:
            assert 0 <= x <= page["width_pt"] and 0 <= y <= page["height_pt"]
            assert b["x"] - 0.011 <= x <= b["x"] + b["width"] + 0.011 and b["y"] - 0.011 <= y <= b["y"] + b["height"] + 0.011


@pytest.mark.parametrize("name", NAMES)
def test_precision_is_0_01(name, results):
    for m in results[name]["pages"][0]["pii"]["matches"]:
        values = [c for p in m["polygon_pt"] for c in p] + list(m["bbox_pt"].values())
        assert all(abs(v * 100 - round(v * 100)) < 1e-6 for v in values)


def test_rotated_pages_swap_the_frame_for_90_and_270(results):
    assert (results["rotated_90"]["pages"][0]["width_pt"], results["rotated_90"]["pages"][0]["height_pt"]) == (1008, 522)
    assert (results["rotated_180"]["pages"][0]["width_pt"], results["rotated_180"]["pages"][0]["height_pt"]) == (522, 1008)
    assert results["cropped"]["pages"][0]["width_pt"] == 450 and results["cropped"]["pages"][0]["height_pt"] == 620
