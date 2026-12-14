import json
from pathlib import Path

import pytest

from barcode_detector.adapters.handler import handle_detect, to_json
from barcode_detector.adapters.ui_app import UiApp
from barcode_detector.config import Config
from barcode_detector.pii.registry import RULES
from pdfgen import Page, barcode_matrix, build_pdf
from pii_baseline_cases import build_cases, differences
from pii_corpus import build_corpus

azf = pytest.importorskip("azure.functions")
import function_app  # noqa: E402

CORPUS = build_corpus()
GOLDEN = json.loads((Path(__file__).parent / "golden" / "baseline_1_0.json").read_text(encoding="utf-8"))


def _post(url, body, monkeypatch=None):
    req = azf.HttpRequest(method="POST", url=url, body=body, headers={"content-type": "application/pdf"})
    return function_app.detect._function.get_user_function()(req)


@pytest.fixture
def pii_on(monkeypatch):
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    monkeypatch.setenv("BD_ISOLATE", "0")


def test_pii_on_returns_masked_match_and_no_value_through_the_azure_entry_point(pii_on):
    r = _post("/api/detect?pii=account_number,email", CORPUS["all_types"].pdf)
    body = json.loads(r.get_body())
    matches = body["pages"][0]["pii"]["matches"]
    assert r.status_code == 200 and {m["pii_type"] for m in matches} == {"account_number", "email"}
    assert all("value" not in m and "*" in m["value_masked"] for m in matches)
    raw_values = [e.value for e in CORPUS["all_types"].expected if e.pii_type in ("account_number", "email")]
    assert not any(v in r.get_body().decode() for v in raw_values)


def test_pii_raw_true_returns_value(pii_on):
    body = json.loads(_post("/api/detect?pii=email&pii_raw=true", CORPUS["type_email"].pdf).get_body())
    expected = CORPUS["type_email"].expected[0].value
    assert [m["value"] for m in body["pages"][0]["pii"]["matches"]] == [expected]


def test_all_selects_every_type(pii_on):
    body = json.loads(_post("/api/detect?pii=all", CORPUS["all_types"].pdf).get_body())
    assert body["pii"]["requested_types"] == sorted(r.id for r in RULES) and len(body["pii"]["requested_types"]) == 14
    found = {m["pii_type"] for m in body["pages"][0]["pii"]["matches"]}
    assert set(r.id for r in RULES) <= found


@pytest.mark.parametrize("case", ["qr_image", "code128_vector", "datamatrix_small", "pdf417", "qr_rotated_90",
                                  "other_line_ocrb", "plain_text_page", "blank_page", "multi_page_mixed"])
def test_default_request_equals_golden_after_normalisation_through_handle_detect(case):
    # a fresh worker per request, like production and like the golden capture
    status, body = handle_detect(build_cases()[case], "application/pdf", Config(isolate=True))
    assert status == 200 and differences(GOLDEN[case], json.loads(to_json(body))) == []


def test_local_ui_detect_path_never_requests_pii(tmp_path):
    ui = UiApp(tmp_path / "gt", cfg=Config(isolate=False, enable_pii=True))
    status, body = ui._detect(CORPUS["all_types"].pdf)
    assert status == 200 and all(p["pii"] == {"status": "not_requested"} for p in body["pages"])
    assert body["pii"]["requested_types"] == []


def test_over_limit_and_corrupt_inputs_still_give_the_existing_error_codes(pii_on):
    for url, body, code, status in [("/api/detect?pii=all", b"", "empty_body", 400),
                                    ("/api/detect?pii=all", b"not a pdf", "invalid_pdf", 422),
                                    ("/api/detect?pii=all", b"%PDF-1.4 corrupt corrupt corrupt", "invalid_pdf", 422)]:
        r = _post(url, body)
        assert r.status_code == status and json.loads(r.get_body())["error"]["code"] == code
    pages = [Page() for _ in range(21)]
    r = _post("/api/detect?pii=all", build_pdf(pages))
    assert r.status_code == 422 and json.loads(r.get_body())["error"]["code"] == "too_many_pages"
    status, payload = handle_detect(b"%PDF" + b"0" * 2048, "application/pdf",
                                    Config(isolate=False, enable_pii=True, max_bytes=1024), query={"pii": ["all"]})
    assert status == 413 and payload["error"]["code"] == "too_large"
