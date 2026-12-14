import pytest

from barcode_detector.adapters.handler import handle_detect, to_json
from barcode_detector.config import Config
from pdfgen import Page, barcode_matrix, build_pdf


def _qr_text_pdf(pages=1):
    out = []
    for i in range(pages):
        pg = Page()
        if i == 0:
            pg.image(barcode_matrix("QRCode", "LIMIT-QR"), 100, 500, 90, 90)
        for j in range(4):
            pg.text(72, 100 + j * 20, 12, "Account Number: 123456789012 on this statement page")
        out.append(pg)
    return build_pdf(out)


def test_env_limits_reach_the_worker_and_trip_pii_limit_exceeded(monkeypatch):
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    monkeypatch.setenv("BD_PII_MAX_PAGE_CHARS", "10")
    monkeypatch.delenv("BD_ISOLATE", raising=False)          # default: isolated worker
    status, body = handle_detect(_qr_text_pdf(), "application/pdf", None, query={"pii": ["all"]})
    assert status == 200 and body["pages"][0]["pii"] == {"status": "error", "error_code": "pii_limit_exceeded"}


def test_env_line_and_match_limits_reach_the_worker(monkeypatch):
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    monkeypatch.setenv("BD_PII_MAX_LINE_CHARS", "5")
    _, body = handle_detect(_qr_text_pdf(), "application/pdf", None, query={"pii": ["all"]})
    assert body["pages"][0]["pii"]["error_code"] == "pii_limit_exceeded"
    monkeypatch.delenv("BD_PII_MAX_LINE_CHARS")
    monkeypatch.setenv("BD_PII_MAX_MATCHES_PER_PAGE", "1")
    _, body = handle_detect(_qr_text_pdf(), "application/pdf", None, query={"pii": ["account_number"]})
    assert body["pages"][0]["pii"]["error_code"] == "pii_limit_exceeded"        # 4 matches > 1


def test_limit_trip_leaves_barcode_results_and_marks_complete_false():
    cfg = Config(isolate=True, enable_pii=True, pii_max_page_chars=10)
    status, body = handle_detect(_qr_text_pdf(2), "application/pdf", cfg, query={"pii": ["all"]})
    assert status == 200 and body["complete"] is False
    page = body["pages"][0]
    assert page["status"] == "ok" and page["detections"][0]["text"] == "LIMIT-QR"
    assert [p["pii"]["status"] for p in body["pages"]] == ["error", "error"]
    assert all(p["status"] == "ok" for p in body["pages"])


def test_deadline_and_page_caps_are_unchanged_by_pii():
    c = Config()
    assert (c.deadline_s, c.max_pages, c.max_bytes) == (180.0, 20, 25 * 1024 * 1024)
    status, body = handle_detect(build_pdf([Page() for _ in range(21)]), "application/pdf",
                                 Config(isolate=False, enable_pii=True), query={"pii": ["all"]})
    assert status == 422 and body["error"]["code"] == "too_many_pages"
    status, body = handle_detect(_qr_text_pdf(), "application/pdf", Config(isolate=True, enable_pii=True, deadline_s=0.05),
                                 query={"pii": ["all"]})
    assert status == 504 and body["error"]["code"] == "deadline_exceeded"
