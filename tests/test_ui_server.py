import http.client
import json
import re
import threading

import pytest

from barcode_detector.adapters.ui_server import build_server
from barcode_detector.config import Config
from pdfgen import Page, barcode_matrix, build_pdf


@pytest.fixture()
def ui(tmp_path):
    pg = Page()
    pg.image(barcode_matrix("QRCode", "UI-TEST"), 100, 300, 90, 90)
    srv, st = build_server(0, tmp_path / "gt", cfg=Config(isolate=False))
    st.test_pdf = build_pdf([pg])
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv, st, tmp_path
    srv.shutdown()
    srv.server_close()


def call(st, method, path, body=None, headers=None, host=None, token=True):
    c = http.client.HTTPConnection("127.0.0.1", st.port, timeout=60)
    h = {"Host": host or f"127.0.0.1:{st.port}"}
    if token:
        h["X-BD-Token"] = st.token
    h.update(headers or {})
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    return r.status, dict(r.getheaders()), r.read()


def test_binds_to_loopback_only(ui):
    srv, st, _ = ui
    assert srv.server_address[0] == "127.0.0.1"


def test_index_has_token_and_security_headers(ui):
    _, st, _ = ui
    s, h, b = call(st, "GET", "/", token=False)
    assert s == 200 and st.token in b.decode()
    csp = h["Content-Security-Policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "form-action 'none'" in csp
    assert h["Cache-Control"] == "no-store" and h["Referrer-Policy"] == "no-referrer"
    assert "Access-Control-Allow-Origin" not in h
    assert not re.search(r"https?://(?!127\.0\.0\.1|localhost)", b.decode())   # no external references


def test_foreign_host_header_is_refused(ui):
    _, st, _ = ui
    assert call(st, "GET", "/", host="evil.example:80", token=False)[0] == 403       # DNS rebinding
    assert call(st, "GET", "/api/ui/labels?id=" + "a" * 64, host="evil.example")[0] == 403


def test_api_requires_the_per_launch_token(ui):
    _, st, _ = ui
    q = "/api/ui/labels?id=" + "a" * 64
    assert call(st, "GET", q, token=False)[0] == 403
    assert call(st, "GET", q, headers={"X-BD-Token": "wrong"}, token=False)[0] == 403
    assert call(st, "GET", q)[0] == 200


def test_cross_origin_post_is_refused(ui):
    _, st, _ = ui
    s, _, _ = call(st, "POST", "/api/ui/labels", b"{}", {"Origin": "http://evil.example"})
    assert s == 403


def test_upload_detect_then_page_image_and_labels(ui):
    _, st, tmp = ui
    s, _, b = call(st, "POST", "/api/ui/detect", st.test_pdf, {"Content-Type": "application/pdf"})
    res = json.loads(b)
    assert s == 200 and res["pages"][0]["detections"][0]["text"] == "UI-TEST" and len(res["doc_id"]) == 64
    s, h, png = call(st, "GET", f"/api/ui/page-image?id={res['doc_id']}&page=1&dpi=60")
    assert s == 200 and png[:8] == b"\x89PNG\r\n\x1a\n"
    gt = {"gt_schema_version": 1, "doc_id": res["doc_id"], "pages": [{"page": 1, "width_pt": 522, "height_pt": 1008,
          "reviewed": True, "items": [{"type": "qr", "provenance": "operator_added",
                                       "polygon_pt": [[1, 1], [9, 1], [9, 9], [1, 9]]}]}]}
    s, _, _ = call(st, "POST", "/api/ui/labels", json.dumps(gt).encode(), {"Content-Type": "application/json"})
    assert s == 200
    saved = (tmp / "gt" / f"{res['doc_id']}.json").read_text()
    assert "UI-TEST" not in saved and "text" not in saved
    s, _, b = call(st, "GET", f"/api/ui/labels?id={res['doc_id']}")
    assert json.loads(b)["labels"]["pages"][0]["reviewed"] is True


def test_labels_with_a_text_field_are_rejected(ui):
    _, st, _ = ui
    bad = {"gt_schema_version": 1, "doc_id": "b" * 64, "pages": [{"page": 1, "width_pt": 5, "height_pt": 5,
           "reviewed": True, "items": [{"type": "qr", "provenance": "operator_added", "text": "SECRET",
                                        "polygon_pt": [[1, 1], [2, 1], [2, 2], [1, 2]]}]}]}
    assert call(st, "POST", "/api/ui/labels", json.dumps(bad).encode())[0] == 400


def test_there_is_no_server_side_file_access(ui):
    _, st, tmp = ui
    (tmp / "secret.pdf").write_bytes(st.test_pdf)
    assert call(st, "GET", "/api/ui/files")[0] == 404                       # no listing of any folder
    for key in ("0", "../../etc/passwd", "secret.pdf", str(tmp / "secret.pdf")):
        assert call(st, "POST", f"/api/ui/detect?key={key}", b"")[0] == 400  # a path or key is ignored: body only
    assert call(st, "GET", "/api/ui/labels?id=../../x")[0] == 400
    assert call(st, "GET", "/api/ui/page-image?id=" + "c" * 64 + "&page=1")[0] == 404


def test_upload_of_a_non_pdf_returns_a_clean_error(ui):
    _, st, _ = ui
    s, _, b = call(st, "POST", "/api/ui/detect", b"hello", {"Content-Type": "application/pdf"})
    assert s == 422 and json.loads(b)["error"]["code"] == "invalid_pdf"
