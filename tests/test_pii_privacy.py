"""Privacy canary: fixed fake values for every PII type must never reach a log, stdout/stderr, an exception text, an
error body, a repr, or any place except the HTTP response body (and the raw value only when raw was asked for).
All assertions use pii_canary.assert_no_leak / leaks (boolean helpers), so a failing run cannot print a value."""
import json
import logging

import pytest

import pii_canary as c
from barcode_detector import pii as pii_pkg
from barcode_detector.adapters import handler
from barcode_detector.adapters.handler import handle_detect, to_json
from barcode_detector.config import Config
from pdfgen import Page, build_pdf
from pii_fakes import TYPES

azf = pytest.importorskip("azure.functions")
import function_app  # noqa: E402

RAW_ALL = c.raw_renderings()
EVERYTHING = c.renderings()
MASKED = {t: c.simple_mask(c.VALUES[t]) for t in TYPES}
OPTION_CANARY = "ZQ-OPT-CANARY-8841"
CODE_CANARY = "ZQ-CODE-CANARY-3317"
EXC_TEXT = " ".join(c.VALUES.values())


def _query(raw):
    return {"pii": ["all"], **({"pii_raw": ["true"]} if raw else {})}


def _channels(caplog, capfd, *extra):
    out = capfd.readouterr()
    return caplog.text + out.out + out.err + "".join(extra)


def _post(url, body, headers=None):
    req = azf.HttpRequest(method="POST", url=url, body=body,
                          headers={"content-type": "application/pdf", **(headers or {})})
    return function_app.detect._function.get_user_function()(req)


# ---------------------------------------------------------------- inline matrix
@pytest.mark.parametrize("raw", [False, True], ids=["raw=false", "raw=true"])
def test_no_value_masked_value_or_file_name_reaches_any_channel_except_the_response(raw, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    status, payload = handle_detect(c.canary_pdf(), "application/pdf", Config(isolate=False, enable_pii=True),
                                    query=_query(raw))
    body = to_json(payload)
    assert status == 200
    matches = payload["pages"][0]["pii"]["matches"]
    assert {m["pii_type"] for m in matches} == set(TYPES)                       # every canary type was found
    assert all(c.leaks(body, [MASKED[t]]) for t in TYPES)                       # the response carries masked values
    assert c.leaks(body, c.raw_renderings()) is raw                             # ... and raw ones only on request
    channels = _channels(caplog, capfd, repr(payload), str(payload), repr(matches))
    c.assert_no_leak(channels, EVERYTHING)
    assert c.FILE_NAME not in caplog.text


def test_the_canary_helpers_do_detect_a_planted_leak(caplog, capfd):
    """Negative control: the same channel capture must fail when a value really is logged or printed."""
    caplog.set_level(logging.DEBUG)
    logging.getLogger("barcode_detector").info("planted %s", c.VALUES["email"])
    assert c.leaks(caplog.text, EVERYTHING)
    caplog.clear()
    print(c.simple_mask(c.VALUES["payment_card"]))
    assert c.leaks(capfd.readouterr().out, EVERYTHING)


# ---------------------------------------------------------------- fault injection, inline
def _boom(*args, **kwargs):
    raise RuntimeError(EXC_TEXT)


@pytest.mark.parametrize("where", ["engine", "masker", "find_pii"])
def test_exception_text_in_the_pii_code_never_reaches_output_or_logs(where, monkeypatch, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(pii_pkg, {"engine": "scan_line", "masker": "mask", "find_pii": "find_pii"}[where], _boom)
    status, payload = handle_detect(c.canary_pdf(), "application/pdf", Config(isolate=False, enable_pii=True),
                                    query=_query(True))
    assert status == 200 and payload["pages"][0]["pii"] == {"status": "error", "error_code": "pii_failed"}
    assert payload["complete"] is False
    c.assert_no_leak(_channels(caplog, capfd, to_json(payload), repr(payload)), EVERYTHING)


def test_exception_text_from_the_detection_call_gives_500_with_a_fixed_message(monkeypatch, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(handler, "detect_isolated", _boom)
    status, payload = handle_detect(c.canary_pdf(), "application/pdf", Config(isolate=False, enable_pii=True),
                                    query=_query(True))
    assert status == 500 and payload["error"] == {"code": "internal_error",
                                                  "message": "The document could not be processed."}
    c.assert_no_leak(_channels(caplog, capfd, to_json(payload)), EVERYTHING)


def test_exception_text_from_the_serialiser_hook_gives_500_with_a_fixed_message(monkeypatch, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    monkeypatch.setenv("BD_ISOLATE", "0")
    monkeypatch.setattr(handler, "_reveal", _boom)
    r = _post("/api/detect?pii=all&pii_raw=true", c.canary_pdf())
    assert r.status_code == 500 and json.loads(r.get_body())["error"]["code"] == "internal_error"
    c.assert_no_leak(_channels(caplog, capfd, r.get_body().decode()), EVERYTHING)


# ---------------------------------------------------------------- option values, code and file names
def test_invalid_option_values_are_not_echoed_or_logged(monkeypatch, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    monkeypatch.setenv("BD_ISOLATE", "0")
    for url in (f"/api/detect?pii={OPTION_CANARY}", f"/api/detect?pii=email&pii_raw={OPTION_CANARY}",
                f"/api/detect?pii={OPTION_CANARY}&pii={OPTION_CANARY}"):
        r = _post(url, c.canary_pdf())
        assert r.status_code == 400 and OPTION_CANARY not in r.get_body().decode()
    assert not c.leaks(_channels(caplog, capfd), [OPTION_CANARY])


def test_code_parameter_value_is_not_logged_or_echoed(monkeypatch, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    monkeypatch.setenv("BD_ISOLATE", "0")
    r = _post(f"/api/detect?code={CODE_CANARY}&pii=email", c.canary_pdf())
    assert r.status_code == 200
    r2 = _post(f"/api/detect?code={CODE_CANARY}&pii=bogus", c.canary_pdf())
    assert r2.status_code == 400
    assert not c.leaks(_channels(caplog, capfd, r.get_body().decode(), r2.get_body().decode()), [CODE_CANARY])


def test_content_disposition_file_name_is_not_logged_or_echoed(monkeypatch, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    monkeypatch.setenv("BD_ISOLATE", "0")
    headers = {"content-disposition": f'attachment; filename="{c.FILE_NAME}"', "x-ms-file-name": c.FILE_NAME}
    r = _post("/api/detect?pii=all", c.canary_pdf(), headers)
    bad = _post("/api/detect?pii=all", b"not a pdf at all", headers)
    assert r.status_code == 200 and bad.status_code == 422
    assert not c.leaks(_channels(caplog, capfd, r.get_body().decode(), bad.get_body().decode()), [c.FILE_NAME])


# ---------------------------------------------------------------- isolated worker (a spawned process)
@pytest.mark.parametrize("raw", [False, True], ids=["raw=false", "raw=true"])
def test_isolated_request_leaks_nothing_to_the_inherited_stdout_stderr_or_logs(raw, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    status, payload = handle_detect(c.canary_pdf(), "application/pdf", Config(isolate=True, enable_pii=True),
                                    query=_query(raw))
    assert status == 200 and payload["pages"][0]["pii"]["status"] == "checked"
    body = to_json(payload)
    assert all(c.leaks(body, [MASKED[t]]) for t in TYPES) and c.leaks(body, c.raw_renderings()) is raw
    c.assert_no_leak(_channels(caplog, capfd, repr(payload), str(payload)), EVERYTHING)


def test_isolated_limit_trip_leaks_nothing(caplog, capfd):
    caplog.set_level(logging.DEBUG)
    status, payload = handle_detect(c.canary_pdf(), "application/pdf",
                                    Config(isolate=True, enable_pii=True, pii_max_page_chars=10), query=_query(True))
    assert status == 200 and payload["pages"][0]["pii"] == {"status": "error", "error_code": "pii_limit_exceeded"}
    c.assert_no_leak(_channels(caplog, capfd, to_json(payload), repr(payload)), EVERYTHING)


def test_isolated_corrupt_text_layer_leaks_nothing(caplog, capfd):
    """A page whose text content stream is malformed (unterminated string, stray operators). The outcome may be any
    status; what matters is that nothing leaks. A second case trips the line cap deterministically."""
    caplog.set_level(logging.DEBUG)
    pg = Page()
    pg.ops.append(f"BT /Helvetica 12 Tf 72 700 Td ({c.VALUES['account_number']} Tj ET")
    pg.ops.append("BT /Missing 12 Tf (((( ) Tj ET Q Q Q")
    pg.text(72, 100, 12, "Statement text line that fills the text layer for the page")
    status, payload = handle_detect(build_pdf([pg]), "application/pdf", Config(isolate=True, enable_pii=True),
                                    query=_query(True))
    assert status in (200, 422)
    status2, payload2 = handle_detect(c.canary_pdf(), "application/pdf",
                                      Config(isolate=True, enable_pii=True, pii_max_line_chars=1), query=_query(True))
    assert status2 == 200 and payload2["pages"][0]["pii"]["error_code"] == "pii_limit_exceeded"
    c.assert_no_leak(_channels(caplog, capfd, json.dumps(payload) if status != 200 else to_json(payload),
                               to_json(payload2) if status2 == 200 else json.dumps(payload2)), c.raw_renderings())
