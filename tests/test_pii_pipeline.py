import pypdfium2 as pdfium
import pytest

from barcode_detector import pii as pii_pkg
from barcode_detector import pipeline, textlayer
from barcode_detector.config import Config
from barcode_detector.pii import RULESET_VERSION
from barcode_detector.pii.request import PiiRequest, parse
from barcode_detector.pipeline import assemble, detect
from barcode_detector.sensitive import Sensitive
from pdfgen import Page, barcode_matrix, build_pdf
from pii_corpus import build_corpus
from pii_lookalikes import lookalike_pdf
from pii_metrics import iou_xywh

CORPUS = build_corpus()
ALL = parse({"pii": ["all"]})
ALL_RAW = parse({"pii": ["all"], "pii_raw": ["true"]})
INLINE = Config(isolate=False, enable_pii=True)
CANARY = "ZQ-FAULT-CANARY-5521"


def _run(pdf, request=ALL, cfg=INLINE):
    return detect(pdf, cfg, request)


def _qr_text_page():
    pg = Page()
    pg.image(barcode_matrix("QRCode", "QR-WITH-TEXT"), 100, 500, 90, 90)
    pg.text(72, 100, 12, "Account Number: 123456789012 on this statement page")
    return build_pdf([pg])


def _bbox_xywh(m):
    b = m["bbox_pt"]
    return (b["x"], b["y"], b["width"], b["height"])


# ---------------------------------------------------------------- not requested
def test_ok_pages_carry_pii_status_not_requested_when_off():
    for pii_arg in (None, PiiRequest.OFF):
        r = detect(CORPUS["type_email"].pdf, Config(isolate=False), pii_arg)
        assert r["pages"][0]["pii"] == {"status": "not_requested"}


def test_pii_machinery_is_not_entered_when_off(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("PII branch entered")
    monkeypatch.setattr(pii_pkg, "find_pii", boom)
    monkeypatch.setattr(textlayer, "select_text_layer", boom)
    r = detect(CORPUS["type_email"].pdf, Config(isolate=False))
    assert r["pages"][0]["status"] == "ok" and r["pages"][0]["pii"]["status"] == "not_requested"


def test_error_pages_carry_no_pii_field(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("render failed")
    monkeypatch.setattr(pipeline, "render_page", boom)
    r = _run(CORPUS["type_email"].pdf)
    assert r["pages"][0]["status"] == "error" and "pii" not in r["pages"][0]


# ---------------------------------------------------------------- not available and the shared gate
def test_scanned_page_is_not_available_and_has_no_matches_key():
    page = _run(CORPUS["image_only"].pdf)["pages"][0]
    assert page["pii"] == {"status": "not_available"} and page["other_lines"] == "not_available"


def test_pii_status_is_not_available_exactly_when_other_lines_is_not_available_on_every_corpus_page():
    pdfs = [d.pdf for d in CORPUS.values()] + [lookalike_pdf()]
    pages = 0
    for data in pdfs:
        for p in _run(data)["pages"]:
            pages += 1
            assert (p["pii"]["status"] == "not_available") == (p["other_lines"] == "not_available"), p["page"]
            assert p["pii"]["status"] in ("checked", "not_available")
    assert pages >= 25


def test_corpus_statuses_match_the_documents_declared_statuses():
    for name, doc in CORPUS.items():
        got = tuple(p["pii"]["status"] for p in _run(doc.pdf)["pages"])
        assert got == doc.statuses, name


def test_page_below_20_characters_is_not_available():
    assert _run(CORPUS["low_text"].pdf)["pages"][0]["pii"]["status"] == "not_available"


def test_barcode_on_a_scanned_page_is_still_detected():
    r = _run(CORPUS["image_only"].pdf)
    dets = r["pages"][0]["detections"]
    assert [d["type"] for d in dets] == ["qr"] and dets[0]["text"] == "SCANNED-PAGE"


def test_hidden_text_page_is_checked_and_reported():
    page = _run(CORPUS["hidden_text"].pdf, ALL_RAW)["pages"][0]
    assert page["pii"]["status"] == "checked"
    assert any(m["pii_type"] == "account_number" for m in page["pii"]["matches"])
    assert page["other_lines"] == "checked"


# ---------------------------------------------------------------- checked
def test_text_page_without_pii_is_checked_with_empty_matches():
    pg = Page()
    for i in range(4):
        pg.text(72, 100 + i * 20, 12, "Thank you for banking with us, see the enclosed notice")
    assert _run(build_pdf([pg]))["pages"][0]["pii"] == {"status": "checked", "matches": []}


def test_matches_key_exists_only_when_checked():
    for doc in CORPUS.values():
        for p in _run(doc.pdf)["pages"]:
            assert ("matches" in p["pii"]) == (p["pii"]["status"] == "checked")
            assert ("error_code" in p["pii"]) == (p["pii"]["status"] == "error")


def test_each_match_has_page_type_geometry_confidence_masked_value_source():
    r = _run(CORPUS["multi_page"].pdf)
    for p in r["pages"]:
        for m in p["pii"].get("matches", []):
            assert m["page"] == p["page"] and m["source"] == "textlayer" and 0 <= m["confidence"] <= 1
            assert len(m["polygon_pt"]) == 4 and isinstance(m["value_masked"], Sensitive) and "value" not in m
            assert set(m["bbox_pt"]) == {"x", "y", "width", "height"} and m["evidence"][0] == "pattern"
    assert {m["page"] for p in r["pages"] for m in p["pii"].get("matches", [])} == {1, 3}


@pytest.mark.parametrize("name", [n for n in CORPUS if n.startswith("type_")] +
                         ["all_types", "premasked", "hidden_text", "multi_page"])
def test_every_expected_corpus_value_is_found_on_the_unrotated_born_digital_documents(name):
    doc = CORPUS[name]
    pages = {p["page"]: p for p in _run(doc.pdf, ALL_RAW)["pages"]}
    for e in doc.expected:
        matches = pages[e.page]["pii"]["matches"]
        hits = [m for m in matches if m["pii_type"] == e.pii_type and m["value"].reveal() == e.value]
        assert hits, (name, e.pii_type)
        assert max(iou_xywh(_bbox_xywh(m), e.box) for m in hits) >= 0.85, (name, e.pii_type)


def test_pre_masked_and_cross_type_cases():
    page = _run(CORPUS["premasked"].pdf, ALL_RAW)["pages"][0]["pii"]["matches"]
    pre = {m["pii_type"]: m for m in page}
    assert pre["account_number"]["value"].reveal() == "XXXX6789" and pre["ssn_tax_id"]["value"].reveal() == "XXX-XX-6789"
    assert pre["account_number"]["confidence"] < 0.65 and pre["account_number"]["value_masked"].reveal() == "****6789"
    pg = Page()
    for i in range(3):
        pg.text(72, 100 + i * 20, 12, "Statement line with filler text number %d here" % i)
    pg.text(72, 300, 12, "Account 4111111111111111 on file")
    types = sorted(m["pii_type"] for m in _run(build_pdf([pg]))["pages"][0]["pii"]["matches"])
    assert types == ["account_number", "payment_card"]


def test_requested_types_only():
    page = _run(CORPUS["all_types"].pdf, parse({"pii": ["email,phone"]}))["pages"][0]
    assert {m["pii_type"] for m in page["pii"]["matches"]} == {"email", "phone"}


def test_same_pdf_and_options_twice_gives_identical_output():
    def reveal(r):
        r = dict(r, elapsed_s=0)
        for p in r["pages"]:
            p["elapsed_s"] = 0
            for m in p["pii"].get("matches", []):
                m["value_masked"] = m["value_masked"].reveal()
                m["value"] = m["value"].reveal()
        return r
    pdf = CORPUS["all_types"].pdf
    assert reveal(_run(pdf, ALL_RAW)) == reveal(_run(pdf, ALL_RAW))


# ---------------------------------------------------------------- faults and limits
def test_pii_fault_leaves_page_ok_barcodes_intact_and_pii_status_error_pii_failed(monkeypatch):
    clean = _run(_qr_text_page(), PiiRequest.OFF)["pages"][0]["detections"]

    def boom(*a, **k):
        raise RuntimeError(CANARY)
    monkeypatch.setattr(pii_pkg, "find_pii", boom)
    r = _run(_qr_text_page())
    page = r["pages"][0]
    assert page["status"] == "ok" and page["pii"] == {"status": "error", "error_code": "pii_failed"}
    assert page["detections"] == clean and page["detections"][0]["type"] == "qr"
    assert r["complete"] is False


def test_page_output_contains_no_exception_text(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError(CANARY)
    monkeypatch.setattr(pii_pkg, "find_pii", boom)
    r = _run(_qr_text_page())
    assert CANARY not in repr(r) and CANARY not in str(r)


def test_page_over_page_char_cap_gives_pii_error_pii_limit_exceeded_and_no_matches_key():
    r = _run(_qr_text_page(), cfg=Config(isolate=False, enable_pii=True, pii_max_page_chars=10))
    p = r["pages"][0]
    assert p["status"] == "ok" and p["pii"] == {"status": "error", "error_code": "pii_limit_exceeded"}
    assert p["detections"][0]["type"] == "qr" and r["complete"] is False


def test_char_count_is_checked_before_get_text_range(monkeypatch):
    calls = []
    original = pdfium.PdfTextPage.get_text_range
    monkeypatch.setattr(pdfium.PdfTextPage, "get_text_range",
                        lambda self, *a, **k: calls.append(1) or original(self, *a, **k))
    _run(_qr_text_page(), cfg=Config(isolate=False, enable_pii=True, pii_max_page_chars=10))
    over_cap = len(calls)
    calls.clear()
    _run(_qr_text_page())
    assert over_cap == 2 and len(calls) == 3    # other_lines and control_strip read once each; PII only when under the cap


def test_line_over_line_cap_trips():
    r = _run(_qr_text_page(), cfg=Config(isolate=False, enable_pii=True, pii_max_line_chars=10))
    assert r["pages"][0]["pii"] == {"status": "error", "error_code": "pii_limit_exceeded"}


def test_matches_over_cap_trips_with_no_partial_matches():
    r = _run(CORPUS["all_types"].pdf, cfg=Config(isolate=False, enable_pii=True, pii_max_matches_per_page=3))
    assert r["pages"][0]["pii"] == {"status": "error", "error_code": "pii_limit_exceeded"}


def test_barcodes_are_unaffected_by_a_limit_trip():
    clean = _run(_qr_text_page(), PiiRequest.OFF)["pages"][0]["detections"]
    tripped = _run(_qr_text_page(), cfg=Config(isolate=False, enable_pii=True, pii_max_page_chars=10))
    assert tripped["pages"][0]["detections"] == clean


# ---------------------------------------------------------------- assemble
def test_default_top_level_pii_is_empty_types_raw_false_and_ruleset_r1():
    r = assemble(1, [], Config(isolate=False), 1.0)
    assert r["pii"] == {"requested_types": [], "raw_values": False, "ruleset_version": "r1"}


def test_requested_types_and_raw_are_echoed_sorted():
    r = assemble(1, [], Config(isolate=False), 1.0, PiiRequest(("email", "phone"), True))
    assert r["pii"] == {"requested_types": ["email", "phone"], "raw_values": True, "ruleset_version": "r1"}
    assert _run(CORPUS["type_email"].pdf, parse({"pii": ["phone,email"]}))["pii"]["requested_types"] == ["email", "phone"]


def test_complete_is_false_when_any_page_has_pii_status_error():
    ok = {"page": 1, "status": "ok", "detections": [], "other_lines": "checked", "pii": {"status": "checked", "matches": []}}
    bad = dict(ok, pii={"status": "error", "error_code": "pii_failed"})
    assert assemble(1, [ok], Config(isolate=False), 1.0)["complete"] is True
    assert assemble(1, [bad], Config(isolate=False), 1.0)["complete"] is False


def test_not_processed_placeholder_pages_carry_no_pii():
    r = assemble(2, [{"page": 1, "status": "ok", "detections": [], "other_lines": "checked",
                      "pii": {"status": "not_requested"}}], Config(isolate=False), 1.0)
    assert "pii" not in r["pages"][1] and r["pages"][1]["status"] == "not_processed"


def test_existing_four_argument_assemble_call_still_works():
    r = assemble(3, [{"page": 1, "status": "ok", "detections": [], "other_lines": "checked"}], Config(isolate=False), 1.0)
    assert [p["status"] for p in r["pages"]] == ["ok", "not_processed", "not_processed"] and r["complete"] is False
