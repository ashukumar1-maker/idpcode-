"""Hostile and malformed input: the service must answer cleanly (never hang, never 5xx for bad documents)."""
import threading
import time

import pytest

from barcode_detector.adapters.handler import handle_detect
from barcode_detector.config import Config
from barcode_detector.isolation import detect_isolated
from barcode_detector.pipeline import detect
from pdfgen import Page, barcode_matrix, build_pdf

INLINE = Config(isolate=False)


def _good():
    pg = Page()
    pg.image(barcode_matrix("QRCode", "HARDEN"), 100, 300, 90, 90)
    return build_pdf([pg])


def test_truncated_pdf_returns_a_client_error_or_a_per_page_error_not_a_crash():
    data = _good()
    for cut in (len(data) // 2, len(data) - 40, 200):
        status, body = handle_detect(data[:cut], "application/pdf", INLINE)
        assert status in (200, 422), (cut, status)
        if status == 200:
            assert all(p["status"] in ("ok", "error") for p in body["pages"])


def test_random_bytes_after_a_pdf_header_are_rejected_cleanly():
    import os
    status, body = handle_detect(b"%PDF-1.7\n" + os.urandom(4096), "application/pdf", INLINE)
    assert status == 422 and body["error"]["code"] == "invalid_pdf"


def test_enormous_page_is_rendered_within_the_pixel_cap_quickly():
    pg = Page(14400, 14400)            # 200 inches square: would be ~3.6 gigapixels at 300 DPI
    t0 = time.monotonic()
    r = detect(build_pdf([pg]), Config(isolate=False))
    p = r["pages"][0]
    assert p["status"] == "ok" and p["raster_px"][0] * p["raster_px"][1] <= INLINE.max_raster_px * 1.01
    assert time.monotonic() - t0 < 60


def test_degenerate_page_size_does_not_crash_the_request():
    pg = Page(0, 0)
    status, body = handle_detect(build_pdf([pg]), "application/pdf", INLINE)
    assert status in (200, 422)
    if status == 200:
        assert body["pages"][0]["status"] in ("ok", "error")


def test_twenty_blank_pages_finish_comfortably():
    t0 = time.monotonic()
    r = detect(build_pdf([Page() for _ in range(20)]), INLINE)
    assert r["complete"] and r["page_count"] == 20 and time.monotonic() - t0 < 90


def test_parallel_requests_through_the_worker_pool_all_succeed():
    pdf, results, errs = _good(), [], []

    def one():
        try:
            results.append(detect_isolated(pdf, Config(isolate=True)))
        except Exception as e:      # pragma: no cover
            errs.append(repr(e))

    threads = [threading.Thread(target=one) for _ in range(3)]
    [t.start() for t in threads]
    [t.join(120) for t in threads]
    assert not errs and len(results) == 3
    assert all(r["pages"][0]["detections"][0]["text"] == "HARDEN" for r in results)


def test_no_files_are_left_behind_by_a_request(tmp_path, monkeypatch):
    import os
    monkeypatch.chdir(tmp_path)
    before = set(os.listdir(tmp_path))
    handle_detect(_good(), "application/pdf", INLINE)
    assert set(os.listdir(tmp_path)) == before
