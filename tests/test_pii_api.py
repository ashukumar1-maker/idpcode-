import json

import pytest

from pdfgen import Page, build_pdf

azf = pytest.importorskip("azure.functions")
import function_app  # noqa: E402
from test_api import _builders, _call  # noqa: E402

KEY = "NOT-A-REAL-KEY"


def _pdf():
    pg = Page()
    pg.text(72, 100, 12, "Email: jane.doe@example.test and some statement text")
    return build_pdf([pg])


def _post(url, body=None, ctype="application/pdf"):
    req = azf.HttpRequest(method="POST", url=url, body=_pdf() if body is None else body, headers={"content-type": ctype})
    return function_app.detect._function.get_user_function()(req)


@pytest.fixture
def pii_on(monkeypatch):
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    monkeypatch.setenv("BD_ISOLATE", "0")


def test_query_parameters_reach_the_handler_including_repeated_names(pii_on):
    r = _post("/api/detect?pii=email&pii=phone")
    assert r.status_code == 400 and json.loads(r.get_body())["error"]["code"] == "invalid_pii_option"
    r = _post("/api/detect?pii=")
    assert r.status_code == 400 and json.loads(r.get_body())["error"]["code"] == "invalid_pii_option"
    r = _post("/api/detect?pii=email")
    body = json.loads(r.get_body())
    assert r.status_code == 200 and body["pages"][0]["pii"]["matches"][0]["value_masked"].endswith(".test")
    assert "value" not in body["pages"][0]["pii"]["matches"][0]


def test_pii_raw_true_returns_value_through_the_entry_point(pii_on):
    body = json.loads(_post("/api/detect?pii=email&pii_raw=true").get_body())
    assert body["pages"][0]["pii"]["matches"][0]["value"] == "jane.doe@example.test"
    assert body["pii"] == {"requested_types": ["email"], "raw_values": True, "ruleset_version": "r1"}


def test_unrelated_and_code_parameters_are_ignored(pii_on):
    r = _post(f"/api/detect?code={KEY}&foo=bar&pii=email")
    assert r.status_code == 200 and KEY not in r.get_body().decode()
    assert _post(f"/api/detect?code={KEY}").status_code == 200


def test_pii_request_with_the_switch_off_is_400(monkeypatch):
    monkeypatch.setenv("BD_ISOLATE", "0")
    monkeypatch.delenv("BD_ENABLE_PII", raising=False)
    r = _post("/api/detect?pii=email")
    assert r.status_code == 400 and json.loads(r.get_body())["error"]["code"] == "pii_not_enabled"


def test_detect_responses_have_cache_control_no_store_and_nosniff_on_200_and_on_errors(monkeypatch):
    monkeypatch.setenv("BD_ISOLATE", "0")
    for url, body, ctype, status in [("/api/detect", None, "application/pdf", 200),
                                     ("/api/detect?pii=bogus", None, "application/pdf", 400),
                                     ("/api/detect", b"", "application/pdf", 400),
                                     ("/api/detect", None, "text/plain", 415)]:
        r = _post(url, body, ctype)
        assert r.status_code == status
        assert r.headers["Cache-Control"] == "no-store" and r.headers["X-Content-Type-Options"] == "nosniff"
        assert r.mimetype == "application/json"


def test_serialisation_failure_returns_500_internal_error_with_fixed_message(monkeypatch):
    canary = "ZQ-SERIALISE-CANARY"
    monkeypatch.setattr(function_app, "handle_detect", lambda *a, **k: (200, {"x": object(), "c": canary}))
    r = _post("/api/detect")
    body = json.loads(r.get_body())
    assert r.status_code == 500 and body["error"]["code"] == "internal_error" and canary not in r.get_body().decode()
    assert r.headers["Cache-Control"] == "no-store"


# ---------------------------------------------------------------- GET /api/pii-types is gone (change-endpoints-and-render.md)
def test_the_types_route_is_removed_and_the_type_list_is_embedded_in_the_page_instead():
    routes = {fb.get_trigger().route: fb.get_trigger().auth_level for fb in _builders()}
    assert "api/pii-types" not in routes and set(routes) == {"api/detect", "api/health", "ui", "api/storage/files",
                                                             "api/storage/detect"}
    assert routes["api/detect"] == azf.AuthLevel.FUNCTION
    assert not hasattr(function_app, "pii_types")


def test_the_full_type_list_still_exists_in_the_library_for_the_embedded_page_config():
    from barcode_detector import pii
    types = pii.list_types()
    assert len(types) == 14 and set(types[0]) == {"id", "label", "locale", "recall", "requires_keyword"}
    assert pii.LIMITATIONS.startswith("Detection is rule-based on the PDF text layer.")
    assert {t["id"] for t in types} >= {"account_number", "person_name", "iban"}
