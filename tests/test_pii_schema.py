import copy
import hashlib
import json
from pathlib import Path

import pytest

jsonschema = pytest.importorskip("jsonschema")

from barcode_detector import SCHEMA_VERSION  # noqa: E402
from barcode_detector.adapters.handler import handle_detect  # noqa: E402
from barcode_detector.config import Config  # noqa: E402
from barcode_detector.pii import LIMITATIONS, RULESET_VERSION, list_types  # noqa: E402
from barcode_detector.pii.registry import RULES  # noqa: E402
from barcode_detector.sensitive import Sensitive  # noqa: E402
from pdfgen import Page, barcode_matrix, build_pdf  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "schemas" / "response.schema.json"
# {schema_version: sha256 of schemas/response.schema.json}. A schema edit needs a new SCHEMA_VERSION and a new pin.
PINNED = {"1.1": "567d00163bc4350871ee9562ab8f086c5877ec355d012a4eeec5118e06a9ab3c"}
ON = Config(isolate=False, enable_pii=True)


def _schema():
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def validate(instance, family=None):
    schema = _schema()
    if family:
        schema = {"$schema": schema["$schema"], "$ref": f"#/$defs/{family}", "$defs": schema["$defs"]}
    jsonschema.Draft202012Validator(schema).validate(plain(instance))


def invalid(instance, family):
    with pytest.raises(jsonschema.ValidationError):
        validate(instance, family)


def plain(node):
    """Tests are an allowed caller of reveal(): the schema checks the serialised shape."""
    if isinstance(node, Sensitive):
        return node.reveal()
    if isinstance(node, dict):
        return {k: plain(v) for k, v in node.items()}
    if isinstance(node, list):
        return [plain(v) for v in node]
    return node


def _text_pdf():
    pg = Page()
    pg.text(72, 100, 12, "Account Number: 123456789012 and Email: jane.doe@example.test")
    pg.text(72, 130, 12, "Statement text line that fills the text layer for the page")
    return build_pdf([pg])


def _scanned_pdf():
    pg = Page()
    pg.image(barcode_matrix("QRCode", "SCHEMA-QR"), 100, 300, 90, 90)
    return build_pdf([pg, Page()])


def _run(pdf, query=None, cfg=ON):
    status, body = handle_detect(pdf, "application/pdf", cfg, query=query)
    assert status == 200
    return body


def test_default_response_validates():
    validate(_run(_text_pdf(), cfg=Config(isolate=False)), "detectResponse")
    validate(_run(_scanned_pdf(), cfg=Config(isolate=False)), "detectResponse")


def test_pii_requested_response_validates():
    body = _run(_text_pdf(), {"pii": ["all"]})
    assert body["pages"][0]["pii"]["matches"]
    validate(body, "detectResponse")


def test_raw_requested_response_validates_and_value_is_allowed_only_with_matches():
    body = _run(_text_pdf(), {"pii": ["all"], "pii_raw": ["true"]})
    validate(body, "detectResponse")
    m = plain(body["pages"][0]["pii"]["matches"][0])
    m_bad = {k: v for k, v in m.items() if k != "value"}
    assert "value" in m
    page = copy.deepcopy(plain(body)["pages"][0])
    page["pii"] = {"status": "not_available", "value": "x"}
    invalid(page, "pageOk")
    validate(m_bad, "piiMatch")


def test_not_available_page_validates():
    body = _run(_scanned_pdf(), {"pii": ["all"]})
    assert [p["pii"] for p in body["pages"]] == [{"status": "not_available"}] * 2
    validate(body, "detectResponse")


def test_page_with_pii_status_error_and_error_code_validates():
    for code, cfg in (("pii_limit_exceeded", Config(isolate=False, enable_pii=True, pii_max_page_chars=10)),):
        body = _run(_text_pdf(), {"pii": ["all"]}, cfg)
        assert body["pages"][0]["pii"] == {"status": "error", "error_code": code} and body["complete"] is False
        validate(body, "detectResponse")
    body["pages"][0]["pii"]["error_code"] = "pii_failed"
    validate(body, "detectResponse")
    body["pages"][0]["pii"]["error_code"] = "other"
    invalid(body, "detectResponse")


def test_matches_are_rejected_unless_status_checked():
    body = plain(_run(_text_pdf(), {"pii": ["all"]}))
    page = body["pages"][0]
    bad = copy.deepcopy(page)
    bad["pii"]["status"] = "not_available"
    invalid(bad, "pageOk")
    bad2 = copy.deepcopy(page)
    bad2["pii"] = {"status": "error", "error_code": "pii_failed", "matches": []}
    invalid(bad2, "pageOk")
    bad3 = copy.deepcopy(page)
    del bad3["pii"]["matches"]
    invalid(bad3, "pageOk")


def test_pii_field_is_rejected_on_error_and_not_processed_pages():
    err = {"page": 1, "status": "error", "error_code": "page_failed", "detections": [], "other_lines": "not_available",
           "elapsed_s": 0.1}
    validate(err, "pageError")
    invalid({**err, "pii": {"status": "not_requested"}}, "pageError")
    np_ = {"page": 2, "status": "not_processed", "detections": [], "other_lines": "not_available"}
    validate(np_, "pageNotProcessed")
    invalid({**np_, "pii": {"status": "not_requested"}}, "pageNotProcessed")
    top = plain(_run(_text_pdf(), cfg=Config(isolate=False)))
    top["page_count"] = 3
    top["pages"] += [err | {"page": 2}, np_ | {"page": 3}]
    validate(top, "detectResponse")


def test_response_with_barcodes_and_other_lines_validates():
    pg = Page()
    pg.image(barcode_matrix("QRCode", "SCHEMA-QR"), 100, 300, 90, 90)
    for i in range(4):
        pg.text(72, 100 + i * 20, 12, "Statement text line that fills the text layer for the page")
    pg.text(72, 700, 12, "0123456789 0123456789 0123", font="OCRB")
    body = _run(build_pdf([pg]), {"pii": ["all"]})
    assert {d["type"] for d in body["pages"][0]["detections"]} >= {"qr"}
    validate(body, "detectResponse")


def test_funcignore_excludes_schemas():
    lines = [l.strip() for l in (ROOT / ".funcignore").read_text().splitlines()]
    assert "schemas" in lines


def test_pii_type_enum_equals_the_registry():
    enum = _schema()["$defs"]["piiType"]["enum"]
    assert enum == [r.id for r in RULES]


# ---------------------------------------------------------------- errors and the types payload
@pytest.mark.parametrize("body,ctype,query,code", [
    (b"", "application/pdf", None, "empty_body"),
    (b"not a pdf", "application/pdf", None, "invalid_pdf"),
    (b"%PDF-1.4", "text/plain", None, "unsupported_media_type"),
])
def test_every_existing_error_code_body_validates(body, ctype, query, code):
    status, payload = handle_detect(body, ctype, ON, query=query)
    assert payload["error"]["code"] == code
    validate(payload, "errorBody")


def test_remaining_existing_codes_validate():
    for code in ("too_large", "too_many_pages", "deadline_exceeded", "internal_error"):
        validate({"error": {"code": code, "message": "fixed"}}, "errorBody")
    invalid({"error": {"code": "made_up", "message": "x"}}, "errorBody")


@pytest.mark.parametrize("query,cfg,code", [
    ({"pii": ["bogus"]}, ON, "invalid_pii_type"),
    ({"pii": [""]}, ON, "invalid_pii_option"),
    ({"pii_raw": ["true"]}, ON, "pii_raw_requires_type"),
    ({"pii": ["email"]}, Config(isolate=False), "pii_not_enabled"),
])
def test_new_400_codes_validate(query, cfg, code):
    status, payload = handle_detect(_text_pdf(), "application/pdf", cfg, query=query)
    assert status == 400 and payload["error"]["code"] == code
    validate(payload, "errorBody")


def test_pii_types_payload_validates():
    payload = {"schema_version": SCHEMA_VERSION, "ruleset_version": RULESET_VERSION, "limitations": LIMITATIONS,
               "types": list(list_types())}
    validate(payload, "typesPayload")
    payload["types"][0]["extra"] = 1
    invalid(payload, "typesPayload")


def test_error_body_has_no_extra_fields():
    invalid({"error": {"code": "empty_body", "message": "x", "detail": "y"}}, "errorBody")
    invalid({"error": {"code": "empty_body", "message": "x"}, "request": "z"}, "errorBody")
    invalid({"error": {"code": "empty_body"}}, "errorBody")


# ---------------------------------------------------------------- the schema changes only with the version
def schema_guard(schema_bytes: bytes, version: str, pins: dict) -> list[str]:
    if version not in pins:
        return ["schema version has no pinned hash"]
    if hashlib.sha256(schema_bytes.replace(b"\r\n", b"\n")).hexdigest() != pins[version]:   # newline-agnostic
        return ["schema changed without a schema_version change"]
    return []


def test_schema_file_hash_is_pinned_to_the_current_schema_version():
    assert schema_guard(SCHEMA_PATH.read_bytes(), SCHEMA_VERSION, PINNED) == []


def test_guard_fails_when_the_schema_changes_without_a_version_change():
    real = hashlib.sha256(SCHEMA_PATH.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    pins = {SCHEMA_VERSION: real}
    assert schema_guard(SCHEMA_PATH.read_bytes(), SCHEMA_VERSION, pins) == []
    assert schema_guard(SCHEMA_PATH.read_bytes() + b" ", SCHEMA_VERSION, pins) != []
    assert schema_guard(SCHEMA_PATH.read_bytes(), "9.9", pins) != []
