import json
import logging

import pytest

from barcode_detector.adapters.handler import handle_detect
from barcode_detector.config import Config
from barcode_detector.isolation import detect_isolated
from pdfgen import Page, barcode_matrix, build_pdf

INLINE = Config(isolate=False)


def _qr_pdf(text="HELLO-QR", pages=1):
    out = []
    for i in range(pages):
        pg = Page()
        if i == 0:
            pg.image(barcode_matrix("QRCode", text), 100, 300, 90, 90)
        out.append(pg)
    return build_pdf(out)


def test_valid_pdf_returns_the_contract_fields():
    status, body = handle_detect(_qr_pdf(), "application/pdf", INLINE)
    assert status == 200
    assert body["schema_version"] == "1.1" and body["complete"] is True and body["page_count"] == 1
    page = body["pages"][0]
    assert {"page", "status", "width_pt", "height_pt", "render_dpi", "other_lines", "detections"} <= set(page)
    d = page["detections"][0]
    assert {"page", "type", "polygon_pt", "bbox_pt", "polygon_px", "bbox_px", "decoded", "text", "confidence"} <= set(d)
    assert d["type"] == "qr" and d["decoded"] and d["text"] == "HELLO-QR" and len(d["polygon_pt"]) == 4
    json.dumps(body)   # serialisable


@pytest.mark.parametrize("body,ctype,status,code", [
    (b"", "application/pdf", 400, "empty_body"),
    (b"not a pdf at all", "application/pdf", 422, "invalid_pdf"),
    (b"%PDF-1.4 corrupt corrupt corrupt", "application/pdf", 422, "invalid_pdf"),
    (b"%PDF-1.4", "text/plain", 415, "unsupported_media_type"),
])
def test_bad_input_returns_4xx_with_stable_code(body, ctype, status, code):
    s, payload = handle_detect(body, ctype, INLINE)
    assert s == status and payload["error"]["code"] == code
    assert "message" in payload["error"]


def test_too_many_pages_is_rejected():
    s, payload = handle_detect(_qr_pdf(pages=21), "application/pdf", INLINE)
    assert s == 422 and payload["error"]["code"] == "too_many_pages"


def test_oversize_body_is_rejected():
    s, payload = handle_detect(b"%PDF" + b"0" * 2048, "application/pdf", Config(isolate=False, max_bytes=1024))
    assert s == 413 and payload["error"]["code"] == "too_large"


def test_isolated_worker_gives_same_result_as_inline():
    pdf = _qr_pdf("ISO-1", pages=2)
    iso = detect_isolated(pdf, Config(isolate=True))
    assert iso["page_count"] == 2 and iso["complete"]
    assert iso["pages"][0]["detections"][0]["text"] == "ISO-1"


def test_deadline_kills_the_worker_and_reports_timeout():
    from barcode_detector.config import BDError
    with pytest.raises(BDError) as e:
        detect_isolated(_qr_pdf(pages=3), Config(isolate=True, deadline_s=0.2))
    assert e.value.code == "deadline_exceeded" and e.value.status == 504


def test_not_processed_pages_are_distinct_from_pages_without_barcodes():
    from barcode_detector.pipeline import assemble
    r = assemble(3, [{"page": 1, "status": "ok", "detections": [], "other_lines": "checked"}], INLINE, 1.0)
    assert [p["status"] for p in r["pages"]] == ["ok", "not_processed", "not_processed"] and r["complete"] is False


def test_decoded_text_never_reaches_logs_or_output(caplog, capsys):
    canary = "CANARY-9f3b2c71-SECRET"
    caplog.set_level(logging.DEBUG)
    status, body = handle_detect(_qr_pdf(canary), "application/pdf", INLINE)
    handle_detect(b"%PDF-1.4 " + canary.encode(), "application/pdf", INLINE)   # error path with content
    assert body["pages"][0]["detections"][0]["text"] == canary                 # returned to the caller ...
    out = capsys.readouterr()
    everything = caplog.text + out.out + out.err
    assert canary not in everything                                           # ... and nowhere else


def test_binary_payload_is_returned_as_base64():
    import base64
    from barcode_detector import pipeline
    c = {"poly": [(0, 0), (10, 0), (10, 10), (0, 10)], "type": "qr", "decoded": True, "text": "x",
         "bytes": b"\xff\xfe\x00\x01", "source": "pass1", "score": 0.9, "confidence": 0.9}
    from barcode_detector.geometry import Frame
    d = pipeline._detection(1, c, Frame(100, 100, 100, 100), 72)
    assert d["text"] is None and base64.b64decode(d["text_b64"]) == b"\xff\xfe\x00\x01"


def test_azure_function_entry_point():
    azf = pytest.importorskip("azure.functions")
    import function_app
    req = azf.HttpRequest(method="POST", url="/api/detect", body=_qr_pdf("FUNC-1"),
                          headers={"content-type": "application/pdf"})
    resp = function_app.detect._function.get_user_function()(req)
    assert resp.status_code == 200 and json.loads(resp.get_body())["pages"][0]["detections"][0]["text"] == "FUNC-1"
    bad = function_app.detect._function.get_user_function()(azf.HttpRequest(method="POST", url="/api/detect", body=b"", headers={}))
    assert bad.status_code == 400 and json.loads(bad.get_body())["error"]["code"] == "empty_body"


def test_detect_route_requires_a_function_key_and_nothing_is_anonymous_except_health_and_ui():
    azf = pytest.importorskip("azure.functions")
    levels = {fb.get_function_name(): fb.get_trigger().auth_level for fb in _builders()}
    assert levels == {"detect": azf.AuthLevel.FUNCTION, "health": azf.AuthLevel.ANONYMOUS, "ui": azf.AuthLevel.ANONYMOUS,
                      "storage_files": azf.AuthLevel.FUNCTION, "storage_detect": azf.AuthLevel.FUNCTION}


_BUILDERS = None


def _builders():
    global _BUILDERS   # app.get_functions() may only be called once per process
    if _BUILDERS is None:
        import function_app
        _BUILDERS = list(function_app.app.get_functions())
    return _BUILDERS


def _call(route, method, url, body=b"", headers=None):
    azf = pytest.importorskip("azure.functions")
    fn = next(fb.get_user_function() for fb in _builders() if fb.get_trigger().route == route)
    req = azf.HttpRequest(method=method, url=url, body=body, headers=headers or {"host": "localhost:7071"},
                          params=dict(p.split("=", 1) for p in url.split("?", 1)[1].split("&")) if "?" in url else {})
    return fn(req)


def test_the_removed_ui_and_api_routes_do_not_exist_on_the_function_host():
    routes = {fb.get_trigger().route for fb in _builders()}
    assert routes == {"api/detect", "api/health", "ui", "api/storage/files", "api/storage/detect"}


def test_ui_is_not_served_unless_the_qa_page_switch_is_on(monkeypatch):
    monkeypatch.delenv("BD_ENABLE_UI", raising=False)
    monkeypatch.delenv("BD_ENABLE_QA_PAGE", raising=False)
    assert _call("ui", "GET", "http://localhost:7071/ui").status_code == 404
    monkeypatch.setenv("BD_ENABLE_UI", "1")          # the local-UI switch no longer has any effect on the Function host
    assert _call("ui", "GET", "http://localhost:7071/ui").status_code == 404
