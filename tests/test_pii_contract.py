import json

import pytest

import barcode_detector
from barcode_detector.adapters.handler import handle_detect
from barcode_detector.config import Config
from pdfgen import Page, build_pdf


def _pdf():
    pg = Page()
    pg.text(72, 100, 12, "Account Number: 123456789012 on this statement page")
    return build_pdf([pg])


def test_schema_version_constant_is_1_1():
    assert barcode_detector.SCHEMA_VERSION == "1.1"


def test_schema_version_is_1_1_in_detect_and_health_responses():
    status, body = handle_detect(_pdf(), "application/pdf", Config(isolate=False))
    assert status == 200 and body["schema_version"] == "1.1"
    azf = pytest.importorskip("azure.functions")
    import function_app
    r = function_app.health._function.get_user_function()(azf.HttpRequest(method="GET", url="/api/health", body=b""))
    assert json.loads(r.get_body())["schema_version"] == "1.1"


def test_default_response_has_the_additive_pii_objects_and_every_1_0_field():
    _, body = handle_detect(_pdf(), "application/pdf", Config(isolate=False))
    assert body["pii"] == {"requested_types": [], "raw_values": False, "ruleset_version": "r1"}
    page = body["pages"][0]
    assert page["pii"] == {"status": "not_requested"}
    assert {"page", "status", "width_pt", "height_pt", "render_dpi", "raster_px", "other_lines", "elapsed_s",
            "detections"} <= set(page)
    assert {"schema_version", "page_count", "complete", "render_dpi", "elapsed_s", "pages"} <= set(body)
    json.dumps(body)       # PII off: still a plain JSON-able dict
