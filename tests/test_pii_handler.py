import json
import logging

import pytest

from barcode_detector.adapters import handler
from barcode_detector.adapters.handler import handle_detect, to_json
from barcode_detector.config import Config
from barcode_detector.sensitive import Sensitive
from pdfgen import Page, build_pdf

ON = Config(isolate=False, enable_pii=True)
OFF = Config(isolate=False)
CANARY = "ZQ-HANDLER-CANARY-9902"


def _pdf():
    pg = Page()
    pg.text(72, 100, 12, "Account Number: 123456789012 and Email: jane.doe@example.test")
    pg.text(72, 130, 12, "Statement text line that fills the text layer for the page")
    return build_pdf([pg])


@pytest.mark.parametrize("query,code", [
    ({"pii": [""]}, "invalid_pii_option"),
    ({"pii": ["email", "phone"]}, "invalid_pii_option"),
    ({"pii": ["all,email"]}, "invalid_pii_option"),
    ({"pii": ["email"], "pii_raw": ["yes"]}, "invalid_pii_option"),
    ({"pii": ["bogus"]}, "invalid_pii_type"),
    ({"pii_raw": ["true"]}, "pii_raw_requires_type"),
])
def test_bad_options_return_400_with_the_stable_code_and_fixed_message(query, code):
    status, body = handle_detect(_pdf(), "application/pdf", ON, query=query)
    assert status == 400 and body["error"]["code"] == code and body["error"]["message"]
    assert set(body) == {"error"} and set(body["error"]) == {"code", "message"}


def test_a_bad_option_runs_no_detection(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("detection ran")
    monkeypatch.setattr(handler, "detect_isolated", boom)
    assert handle_detect(_pdf(), "application/pdf", ON, query={"pii": ["bogus"]})[0] == 400


def test_validation_order_is_media_type_then_options_then_body():
    assert handle_detect(b"%PDF", "text/plain", ON, query={"pii": ["bogus"]})[0] == 415
    status, body = handle_detect(b"", "application/pdf", ON, query={"pii": ["bogus"]})
    assert status == 400 and body["error"]["code"] == "invalid_pii_type"
    status, body = handle_detect(b"", "application/pdf", ON, query={"pii": ["email"]})
    assert status == 400 and body["error"]["code"] == "empty_body"


@pytest.mark.parametrize("query", [{"pii": [CANARY]}, {"pii": ["email"], "pii_raw": [CANARY]}, {"pii": [CANARY] * 2}])
def test_message_never_contains_the_offending_value(query):
    status, body = handle_detect(_pdf(), "application/pdf", ON, query=query)
    assert status == 400 and CANARY not in json.dumps(body)


def test_pii_requested_while_switch_off_is_400_pii_not_enabled_with_no_detection(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("detection ran")
    monkeypatch.setattr(handler, "detect_isolated", boom)
    status, body = handle_detect(_pdf(), "application/pdf", OFF, query={"pii": ["email"]})
    assert status == 400 and body["error"]["code"] == "pii_not_enabled"
    status, body = handle_detect(b"", "application/pdf", OFF, query={"pii": ["all"], "pii_raw": ["true"]})
    assert body["error"]["code"] == "pii_not_enabled"       # the switch is checked before the body


def test_pii_off_request_is_unaffected_by_the_switch():
    for cfg in (ON, OFF):
        status, body = handle_detect(_pdf(), "application/pdf", cfg)
        assert status == 200 and body["pages"][0]["pii"] == {"status": "not_requested"}
        status, body = handle_detect(_pdf(), "application/pdf", cfg, query={"pii_raw": ["false"], "code": ["k"]})
        assert status == 200


def test_valid_pii_request_with_switch_on_reaches_detection_with_the_parsed_request(monkeypatch):
    seen = {}
    real = handler.detect_isolated

    def spy(data, cfg=None, pii=None):
        seen["pii"] = pii
        return real(data, cfg, pii)
    monkeypatch.setattr(handler, "detect_isolated", spy)
    status, body = handle_detect(_pdf(), "application/pdf", ON, query={"pii": ["phone,email"], "pii_raw": ["true"]})
    assert status == 200 and (seen["pii"].types, seen["pii"].raw) == (("email", "phone"), True)
    assert body["pii"] == {"requested_types": ["email", "phone"], "raw_values": True, "ruleset_version": "r1"}


def test_default_call_without_query_still_works():
    assert handle_detect(_pdf(), "application/pdf", OFF)[0] == 200
    assert handle_detect(_pdf(), None, OFF)[0] == 200


def _done_record(caplog):
    return [r for r in caplog.records if r.getMessage().startswith("request done")][0]


def test_request_done_record_has_pii_counts_per_type_and_pii_raw_boolean_only(caplog):
    caplog.set_level(logging.DEBUG)
    status, body = handle_detect(_pdf(), "application/pdf", ON, query={"pii": ["all"], "pii_raw": ["true"]})
    rec = _done_record(caplog)
    expected = {}
    for p in body["pages"]:
        for m in p["pii"]["matches"]:
            expected[m["pii_type"]] = expected.get(m["pii_type"], 0) + 1
    assert rec.pii_counts == expected and expected["account_number"] == 1 and expected["email"] == 1
    assert rec.pii_raw is True


def test_no_pii_fields_are_empty_defaults_when_pii_is_off(caplog):
    caplog.set_level(logging.DEBUG)
    handle_detect(_pdf(), "application/pdf", ON)
    rec = _done_record(caplog)
    assert rec.pii_counts == {} and rec.pii_raw is False        # pinned: the fields are always present


def test_log_message_has_no_values_masked_values_or_filenames(caplog):
    caplog.set_level(logging.DEBUG)
    handle_detect(_pdf(), "application/pdf", ON, query={"pii": ["all"], "pii_raw": ["true"], "code": [CANARY]})
    text = caplog.text + "".join(repr(r.__dict__) for r in caplog.records)
    for needle in ("123456789012", "9012", "jane.doe", "example.test", CANARY):
        assert needle not in text


def test_to_json_reveals_masked_values_and_raw_only_when_present():
    payload = {"m": [{"value_masked": Sensitive("****1234")}, {"value_masked": Sensitive("****9"), "value": Sensitive("12349")}]}
    out = json.loads(to_json(payload))
    assert out["m"][0] == {"value_masked": "****1234"} and out["m"][1]["value"] == "12349"


def test_plain_json_dumps_of_a_pii_payload_raises_type_error():
    status, body = handle_detect(_pdf(), "application/pdf", ON, query={"pii": ["email"]})
    assert status == 200
    with pytest.raises(TypeError):
        json.dumps(body)
    assert "jane.doe" in to_json(body) or "****" in to_json(body)


def test_to_json_raises_for_unknown_object_types():
    with pytest.raises(TypeError):
        to_json({"x": object()})
    with pytest.raises(TypeError):
        to_json({"x": {1, 2}})


def test_raw_value_key_is_absent_not_null_when_not_requested():
    _, body = handle_detect(_pdf(), "application/pdf", ON, query={"pii": ["email"]})
    assert '"value"' not in to_json(body) and '"value": null' not in to_json(body)
    _, raw = handle_detect(_pdf(), "application/pdf", ON, query={"pii": ["email"], "pii_raw": ["true"]})
    assert "jane.doe@example.test" in to_json(raw)
