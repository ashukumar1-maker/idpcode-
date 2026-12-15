"""The Function App's route table (change-endpoints-and-render.md section 1/2/4, plus the Azure Storage source):
POST /api/detect (function key), GET /api/health (anonymous), GET /ui (anonymous, only with BD_ENABLE_QA_PAGE=1),
GET /api/storage/files and POST /api/storage/detect (function key)."""
import html
import json
import re

import pytest

azf = pytest.importorskip("azure.functions")
from test_api import _builders, _call  # noqa: E402

HOST = {"host": "idp-barcode-detector-qa.azurewebsites.net"}
BASE = "https://x.azurewebsites.net"


@pytest.fixture
def qa_on(monkeypatch):
    monkeypatch.setenv("BD_ENABLE_QA_PAGE", "1")
    monkeypatch.delenv("BD_ENABLE_UI", raising=False)
    monkeypatch.delenv("BD_ENABLE_PII", raising=False)


def _config_of(html_text: str) -> dict:
    m = re.search(r'data-pii-config="([^"]*)"', html_text)
    assert m, "configuration block has no data-pii-config attribute"
    return json.loads(html.unescape(m.group(1)))


# ------------------------------------------------------------------------------------------------ route table
def test_exactly_five_functions_with_the_expected_routes_methods_and_auth():
    fns = {fb.get_function_name(): fb.get_trigger() for fb in _builders()}
    assert set(fns) == {"detect", "health", "ui", "storage_files", "storage_detect"}
    assert {n: t.route for n, t in fns.items()} == {"detect": "api/detect", "health": "api/health", "ui": "ui",
                                                    "storage_files": "api/storage/files",
                                                    "storage_detect": "api/storage/detect"}
    assert {n: sorted(getattr(m, "value", m) for m in t.methods) for n, t in fns.items()} == \
        {"detect": ["POST"], "health": ["GET"], "ui": ["GET"], "storage_files": ["GET"], "storage_detect": ["POST"]}
    assert fns["detect"].auth_level == azf.AuthLevel.FUNCTION
    assert fns["storage_files"].auth_level == azf.AuthLevel.FUNCTION
    assert fns["storage_detect"].auth_level == azf.AuthLevel.FUNCTION
    assert fns["health"].auth_level == azf.AuthLevel.ANONYMOUS
    assert fns["ui"].auth_level == azf.AuthLevel.ANONYMOUS


def test_no_route_has_a_placeholder_and_the_removed_routes_are_gone():
    routes = {fb.get_trigger().route for fb in _builders()}
    assert not [r for r in routes if "{" in r]
    for gone in ("api/pii-types", "review", "api/ui/detect", "api/ui/labels", "api/ui/page-image",
                 "static/qa.js", "static/qa.css", "static/simple.js"):
        assert gone not in routes, gone


def test_function_app_no_longer_wires_the_local_ui_app():
    import function_app
    for name in ("_ui_app", "_serve_ui", "_register", "pii_types", "ui_review"):
        assert not hasattr(function_app, name), name


# ------------------------------------------------------------------------------------------------ /ui gating
def test_ui_is_404_unless_the_qa_page_switch_is_on(monkeypatch):
    monkeypatch.delenv("BD_ENABLE_QA_PAGE", raising=False)
    monkeypatch.delenv("BD_ENABLE_UI", raising=False)
    assert _call("ui", "GET", BASE + "/ui", headers=HOST).status_code == 404
    assert _call("ui", "GET", BASE + "/ui?asset=qa.js", headers=HOST).status_code == 404
    monkeypatch.setenv("BD_ENABLE_QA_PAGE", "0")
    assert _call("ui", "GET", BASE + "/ui", headers=HOST).status_code == 404


def test_bd_enable_ui_has_no_effect_on_the_function_host(monkeypatch):
    monkeypatch.delenv("BD_ENABLE_QA_PAGE", raising=False)
    monkeypatch.setenv("BD_ENABLE_UI", "1")
    assert _call("ui", "GET", "http://localhost:7071/ui").status_code == 404


def test_ui_serves_the_html_with_security_headers(qa_on):
    r = _call("ui", "GET", BASE + "/ui", headers=HOST)
    text = r.get_body().decode()
    assert r.status_code == 200 and r.headers["Content-Type"].startswith("text/html") and 'id="key"' in text
    assert 'src="/ui?asset=qa.js"' in text and 'href="/ui?asset=qa.css"' in text and "/static/" not in text
    csp = r.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp and "unsafe" not in csp and "http" not in csp
    assert r.headers["Cache-Control"] == "no-store" and r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Referrer-Policy"] == "no-referrer"
    assert not re.search(r"<script(?![^>]*\bsrc=)", text) and not re.search(r"\son[a-z]+\s*=", text)


def test_ui_asset_allow_list_is_exactly_qa_js_and_qa_css(qa_on):
    js = _call("ui", "GET", BASE + "/ui?asset=qa.js", headers=HOST)
    css = _call("ui", "GET", BASE + "/ui?asset=qa.css", headers=HOST)
    assert js.status_code == 200 and js.headers["Content-Type"].startswith("text/javascript")
    assert css.status_code == 200 and css.headers["Content-Type"].startswith("text/css")
    assert b"use strict" in js.get_body() and b"--decoded" in css.get_body()
    assert "default-src 'self'" in js.headers["Content-Security-Policy"] and js.headers["X-Content-Type-Options"] == "nosniff"
    for bad in ("qa.html", "../qa.js", "..%2Fqa.js", "qa.js%00", "QA.JS", "simple.js", "function_app.py", "", "qa.js/", "a%2Fb"):
        r = _call("ui", "GET", BASE + "/ui?asset=" + bad, headers=HOST)
        assert r.status_code == 200 and r.headers["Content-Type"].startswith("text/html"), bad     # the HTML page, never a file
        assert b"use strict" not in r.get_body() and b'id="key"' in r.get_body(), bad
    both = _call("ui", "GET", BASE + "/ui?asset=qa.js&asset=qa.css", headers=HOST)
    assert both.headers["Content-Type"].startswith("text/html")


def test_ui_only_answers_get_and_has_no_static_siblings(qa_on):
    fns = {fb.get_function_name(): fb.get_trigger() for fb in _builders()}
    assert [getattr(m, "value", m) for m in fns["ui"].methods] == ["GET"]


# ------------------------------------------------------------------------------------------------ embedded config
def test_html_embeds_the_14_types_without_any_key_when_pii_is_enabled(qa_on, monkeypatch):
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    from barcode_detector import pii
    r = _call("ui", "GET", BASE + "/ui", headers={})                       # no key, no extra request
    text = r.get_body().decode()
    cfg = _config_of(text)
    assert cfg["enabled"] is True and len(cfg["types"]) == 14
    assert [t["id"] for t in cfg["types"]] == [t["id"] for t in pii.list_types()]
    assert cfg["limitations"] == pii.LIMITATIONS
    assert "__PII_CONFIG__" not in text and "__" not in re.search(r'<section[^>]*data-pii-config[^>]*>', text).group(0)


def test_html_embeds_the_not_enabled_state_when_pii_is_off(qa_on):
    text = _call("ui", "GET", BASE + "/ui", headers={}).get_body().decode()
    assert _config_of(text)["enabled"] is False and "__PII_CONFIG__" not in text


def test_embedded_values_are_html_escaped(qa_on, monkeypatch):
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    import function_app
    evil = '"><script>alert(1)</script>&\'x'
    monkeypatch.setattr(function_app.pii, "LIMITATIONS", evil)
    text = _call("ui", "GET", BASE + "/ui", headers={}).get_body().decode()
    attr = re.search(r'data-pii-config="([^"]*)"', text).group(1)       # the attribute value ends at the first quote
    assert "<" not in attr and ">" not in attr and "'" not in attr
    assert "<script>alert" not in text
    assert _config_of(text)["limitations"] == evil


def test_the_page_html_is_not_cached_between_requests(qa_on, monkeypatch):
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    on = _config_of(_call("ui", "GET", BASE + "/ui", headers={}).get_body().decode())
    monkeypatch.delenv("BD_ENABLE_PII")
    off = _config_of(_call("ui", "GET", BASE + "/ui", headers={}).get_body().decode())
    assert on["enabled"] is True and off["enabled"] is False


def test_served_qa_page_asks_for_the_page_pictures_and_the_csp_allows_data_images(qa_on):
    js = _call("ui", "GET", BASE + "/ui?asset=qa.js", headers=HOST)
    assert b'"images", "true"' in js.get_body() and b"data:image/png;base64," in js.get_body()
    assert "img-src 'self' data:" in js.headers["Content-Security-Policy"]
    assert "page picture itself is not shown" not in _call("ui", "GET", BASE + "/ui", headers=HOST).get_body().decode()


def test_the_detect_route_is_still_the_single_json_serialiser_for_images(monkeypatch):
    import function_app
    from barcode_detector.adapters import handler
    monkeypatch.setenv("BD_ISOLATE", "0")
    seen = []
    real = handler.to_json
    monkeypatch.setattr(function_app, "to_json", lambda p: seen.append(p) or real(p))
    from pdfgen import Page, build_pdf
    req = azf.HttpRequest(method="POST", url="/api/detect?images=true", body=build_pdf([Page(100, 100)]),
                          headers={"content-type": "application/pdf"})
    r = function_app.detect._function.get_user_function()(req)
    assert r.status_code == 200 and len(seen) == 1 and "image" in seen[0]["pages"][0]
    assert r.mimetype == "application/json" and json.loads(r.get_body())["pages"][0]["image"]["mime"] == "image/png"


def test_health_is_unchanged():
    import function_app
    r = function_app.health._function.get_user_function()(azf.HttpRequest(method="GET", url="/api/health", body=b""))
    assert r.status_code == 200 and json.loads(r.get_body()) == {"status": "ok", "schema_version": "1.1"}
