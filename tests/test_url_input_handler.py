"""FR-26 handler integration: JSON {"url"} input, validation order, privacy canary over every failure code and the
success path, import boundary. The network is never touched (injected fetcher / resolver / getter)."""
import ast
import functools
import json
import logging
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from barcode_detector.adapters import fetch_url, handler
from barcode_detector.adapters.handler import handle_detect, to_json
from barcode_detector.config import Config
from pdfgen import Page, barcode_matrix, build_pdf
from test_fetch_url import Getter, Resp, resolver_for

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "barcode_detector"
ON = Config(isolate=False, enable_url_input=True, enable_pii=True)
OFF = Config(isolate=False, enable_pii=True)
JSON_CT = "application/json"

TOKEN = "ZQSASTOKENCANARY8841"
BLOB = "ZQ-BLOB-CANARY-3317.pdf"
HOST = "zqcanaryacct.blob.core.windows.net"
URL = f"https://{HOST}/zqcontainer/{BLOB}?sv=2024-11-04&sig={TOKEN}"
CANARIES = (TOKEN, BLOB, HOST, "zqcanaryacct", "zqcontainer", "sv=2024")


def _pdf(text="URL-QR"):
    pg = Page()
    pg.image(barcode_matrix("QRCode", text), 100, 300, 90, 90)
    pg.text(72, 100, 12, "Contact: url.input@example.test")
    return build_pdf([pg])


PDF = _pdf()


def body_of(url=URL, **extra):
    return json.dumps({"url": url, **extra}).encode()


def fetcher_returning(data):
    calls = []

    def f(url, cfg):
        calls.append(url)
        return data
    f.calls = calls
    return f


def no_fetch(url, cfg):
    raise AssertionError("fetch must not run")


@pytest.fixture
def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network used")
    for name in ("getaddrinfo", "gethostbyname", "create_connection", "socket"):
        monkeypatch.setattr(socket, name, boom)


# ------------------------------------------------------------------------------------- switch and shape
@pytest.mark.parametrize("ct", [JSON_CT, "application/json; charset=utf-8", "Application/JSON", " application/json ;x=1"])
def test_switch_off_json_url_is_400_url_input_not_enabled_and_no_socket_is_opened(ct, no_network):
    s, p = handle_detect(body_of(), ct, OFF)
    assert s == 400 and p["error"]["code"] == "url_input_not_enabled"


def test_switch_defaults_off_from_the_environment(monkeypatch, no_network):
    monkeypatch.delenv("BD_ENABLE_URL_INPUT", raising=False)
    s, p = handle_detect(body_of(), JSON_CT, None)
    assert s == 400 and p["error"]["code"] == "url_input_not_enabled"


@pytest.mark.parametrize("raw", [b"", b"   ", b"not json", b"[]", b"{}", b'"str"', b"null", b"123", b'{"url": 1}',
                                 b'{"url": null}', b'{"url": ["https://x"]}', b'{"url": ""}',
                                 b'{"url": "https://x.blob.core.windows.net/a", "extra": 1}', b'{"URL": "https://x"}',
                                 b'{"url": "https://x.blob.core.windows.net/a", "url2": "b"}', b"\xff\xfe\x00",
                                 b'{"url": "' + b"a" * 20000 + b'"}', b"%PDF-1.4 raw pdf body", b"[" * 5000])
def test_bad_json_shapes_are_invalid_url_with_the_switch_on_or_off(raw, no_network):
    for cfg in (ON, OFF):
        s, p = handle_detect(raw, JSON_CT, cfg, fetcher=no_fetch)
        assert s == 400 and p["error"]["code"] == "invalid_url", raw[:20]


def test_message_is_constant_whatever_the_input(no_network):
    msgs = {handle_detect(r, JSON_CT, ON, fetcher=no_fetch)[1]["error"]["message"]
            for r in (b"x", b"[]", b'{"url": 5}', b'{"url":"u","k":1}')}
    assert msgs == {fetch_url.MESSAGES["invalid_url"]}


def test_media_types_application_json_is_accepted_only_for_this_feature():
    s, p = handle_detect(b"%PDF-1.4", "text/plain", ON)
    assert s == 415 and p["error"]["code"] == "unsupported_media_type"
    s, p = handle_detect(b"%PDF-1.4", "application/xml", ON)
    assert s == 415
    s, p = handle_detect(b"%PDF-1.4", "application/vnd.api+json", ON)
    assert s == 415
    # a JSON body that is a PDF, or any non-URL JSON, is not treated as a PDF upload
    s, p = handle_detect(PDF, JSON_CT, ON, fetcher=no_fetch)
    assert s == 400 and p["error"]["code"] == "invalid_url"


def test_validation_order_media_shape_switch_pii_options_fetch_detect(no_network):
    # shape before switch
    assert handle_detect(b"[]", JSON_CT, OFF)[1]["error"]["code"] == "invalid_url"
    # switch before pii options
    s, p = handle_detect(body_of(), JSON_CT, OFF, query={"pii": ["bogus"]})
    assert p["error"]["code"] == "url_input_not_enabled"
    # pii options before fetch
    for query, code in (({"pii": ["bogus"]}, "invalid_pii_type"), ({"pii_raw": ["true"]}, "pii_raw_requires_type"),
                        ({"pii": [""]}, "invalid_pii_option")):
        s, p = handle_detect(body_of(), JSON_CT, ON, query=query, fetcher=no_fetch)
        assert (s, p["error"]["code"]) == (400, code)
    s, p = handle_detect(body_of(), JSON_CT, Config(isolate=False, enable_url_input=True), query={"pii": ["email"]},
                         fetcher=no_fetch)
    assert (s, p["error"]["code"]) == (400, "pii_not_enabled")
    # fetch before detection
    spy = []
    f = fetcher_returning(b"%PDF-1.4 corrupt corrupt")
    s, p = handle_detect(body_of(), JSON_CT, ON, fetcher=f)
    assert (s, p["error"]["code"]) == (422, "invalid_pdf") and len(f.calls) == 1 and spy == []


# ------------------------------------------------------------------------------------- the pipeline path
def _scrub(r):
    r = json.loads(to_json(r))
    r.pop("elapsed_s", None)
    for page in r.get("pages", []):
        page.pop("elapsed_s", None)
    return r


def test_fetched_pdf_gives_the_same_result_as_uploading_it():
    f = fetcher_returning(PDF)
    s, via_url = handle_detect(body_of(), JSON_CT, ON, fetcher=f)
    s2, upload = handle_detect(PDF, "application/pdf", ON)
    assert s == s2 == 200 and f.calls == [URL]
    assert _scrub(via_url) == _scrub(upload)
    assert via_url["pages"][0]["detections"][0]["text"] == "URL-QR"


@pytest.mark.parametrize("query", [{"pii": ["email"]}, {"pii": ["email"], "pii_raw": ["true"]}, {"pii": ["all"]}])
def test_pii_options_work_with_url_input_like_with_upload(query):
    _, via_url = handle_detect(body_of(), JSON_CT, ON, query=query, fetcher=fetcher_returning(PDF))
    _, upload = handle_detect(PDF, "application/pdf", ON, query=query)
    assert _scrub(via_url) == _scrub(upload)
    assert via_url["pii"]["raw_values"] is ("pii_raw" in query)
    assert via_url["pages"][0]["pii"]["status"] == "checked"


def test_the_default_fetcher_is_fetch_url_fetch_called_with_the_url_and_config(monkeypatch):
    seen = []

    def fake(url, cfg):
        seen.append((url, cfg))
        return PDF
    monkeypatch.setattr(fetch_url, "fetch", fake)
    s, _ = handle_detect(body_of(), JSON_CT, ON)
    assert s == 200 and seen == [(URL, ON)]


def test_time_spent_fetching_is_counted_against_the_request_deadline(monkeypatch):
    import time
    got = []
    monkeypatch.setattr(handler, "detect_isolated", lambda data, cfg, pii=None: got.append(cfg.deadline_s) or
                        {"page_count": 0, "complete": True, "elapsed_s": 0, "pages": []})

    def slow(url, cfg):
        time.sleep(0.2)
        return PDF
    handle_detect(body_of(), JSON_CT, Config(isolate=False, enable_url_input=True, deadline_s=100.0), fetcher=slow)
    handle_detect(PDF, "application/pdf", Config(isolate=False, deadline_s=100.0))
    assert got[0] < 99.9 and got[0] > 90 and got[1] == 100.0               # raw path untouched


def test_raw_body_path_is_unchanged_and_never_fetches(no_network):
    s, p = handle_detect(PDF, "application/pdf", OFF, fetcher=no_fetch)
    assert s == 200 and p["pages"][0]["detections"][0]["text"] == "URL-QR"
    s, p = handle_detect(PDF, None, OFF, fetcher=no_fetch)
    assert s == 200
    s, p = handle_detect(PDF, "application/octet-stream", ON, fetcher=no_fetch)
    assert s == 200


def test_allow_list_failures_open_no_socket_through_the_default_fetcher(no_network):
    for url in ("http://a.blob.core.windows.net/c/b", "https://a.blob.core.windows.net:444/c/b",
                "https://u@a.blob.core.windows.net/c/b", "https://example.com/c/b", "https://10.0.0.1/c/b",
                "https://localhost/c/b", "https://x.blob.core.windows.net.evil.com/c/b",
                "https://evilblob.core.windows.net/c/b"):
        s, p = handle_detect(body_of(url), JSON_CT, ON)
        assert (s, p["error"]["code"]) == (400, "url_host_not_allowed"), url


# ------------------------------------------------------------------------------------- privacy canary
def _stub(ips=("20.60.1.2",), resp=None, exc=None):
    g = Getter(resp if resp is not None else Resp(chunks=[PDF]), exc)
    return functools.partial(fetch_url.fetch, resolver=resolver_for(*ips), get=g)


SCENARIOS = [
    # id, json body, config, fetcher, expected status, expected code
    ("not_enabled", body_of(), OFF, None, 400, "url_input_not_enabled"),
    ("invalid_json", b'{"url": "' + URL.encode(), ON, None, 400, "invalid_url"),
    ("extra_key", body_of(zq=TOKEN), ON, None, 400, "invalid_url"),
    ("url_not_string", json.dumps({"url": [URL]}).encode(), ON, None, 400, "invalid_url"),
    ("bad_port", body_of(URL.replace(HOST, HOST + ":99999")), ON, None, 400, "invalid_url"),
    ("http", body_of(URL.replace("https", "http")), ON, None, 400, "url_host_not_allowed"),
    ("userinfo", body_of(URL.replace("https://", "https://" + TOKEN + "@")), ON, None, 400, "url_host_not_allowed"),
    ("other_host", body_of(URL.replace(HOST, "zqcanaryhost.evil.example")), ON, None, 400, "url_host_not_allowed"),
    ("suffix_trick", body_of(URL.replace(HOST, HOST + ".evil.com")), ON, None, 400, "url_host_not_allowed"),
    ("ip_literal", body_of(URL.replace(HOST, "169.254.169.254")), ON, None, 400, "url_host_not_allowed"),
    ("private_resolution", body_of(), ON, _stub(ips=("10.0.0.7",)), 400, "url_host_not_allowed"),
    ("metadata_resolution", body_of(), ON, _stub(ips=("169.254.169.254",)), 400, "url_host_not_allowed"),
    ("resolution_failure", body_of(), ON, _stub(ips=()), 502, "fetch_failed"),
    ("forbidden", body_of(), ON, _stub(resp=Resp(status=403, chunks=[TOKEN.encode()])), 502, "fetch_failed"),
    ("not_found", body_of(), ON, _stub(resp=Resp(status=404, chunks=[BLOB.encode()])), 502, "fetch_failed"),
    ("redirect", body_of(), ON, _stub(resp=Resp(status=302, headers={"location": URL})), 502, "fetch_failed"),
    ("transport_error", body_of(), ON, _stub(exc=OSError(URL)), 502, "fetch_failed"),
    ("read_error", body_of(), ON, _stub(resp=Resp(exc=ConnectionError(TOKEN))), 502, "fetch_failed"),
    ("connect_timeout", body_of(), ON, _stub(exc=TimeoutError(URL)), 504, "fetch_timeout"),
    ("read_timeout", body_of(), ON, _stub(resp=Resp(exc=TimeoutError(TOKEN))), 504, "fetch_timeout"),
    ("oversize_header", body_of(), Config(isolate=False, enable_url_input=True, max_bytes=1024),
     _stub(resp=Resp(headers={"content-length": "999999"})), 413, "too_large"),
    ("oversize_stream", body_of(), Config(isolate=False, enable_url_input=True, max_bytes=1024),
     _stub(resp=Resp(chunks=[b"%PDF" + b"0" * 2000])), 413, "too_large"),
    ("not_a_pdf", body_of(), ON, _stub(resp=Resp(chunks=[b"<html>" + URL.encode() + b"</html>"])), 422, "invalid_pdf"),
    ("empty_payload", body_of(), ON, _stub(resp=Resp(chunks=[])), 400, "empty_body"),
    ("bad_pii_option", body_of(), ON, "pii", 400, "invalid_pii_type"),
]


@pytest.mark.parametrize("name,raw,cfg,fetcher,status,code", SCENARIOS, ids=[s[0] for s in SCENARIOS])
def test_no_url_token_blob_or_host_reaches_any_response_log_or_output_on_every_failure(
        name, raw, cfg, fetcher, status, code, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    query = {"pii": [TOKEN]} if fetcher == "pii" else None
    s, p = handle_detect(raw, JSON_CT, cfg, query=query, fetcher=None if fetcher == "pii" else fetcher)
    assert (s, p["error"]["code"]) == (status, code)
    out = capfd.readouterr()
    channels = to_json(p) + caplog.text + out.out + out.err + repr(p)
    for secret in CANARIES:
        assert secret not in channels, name
    if code in fetch_url.MESSAGES:
        assert p["error"]["message"] == fetch_url.MESSAGES[code]
    assert not any(r.exc_info for r in caplog.records)                       # no traceback text in the logs


def test_the_canary_check_detects_a_planted_leak(caplog):
    caplog.set_level(logging.DEBUG)
    logging.getLogger("barcode_detector").info("planted %s", URL)
    assert TOKEN in caplog.text


def test_success_path_leaks_nothing_and_logs_only_input_bytes_and_seconds(caplog, capfd):
    caplog.set_level(logging.DEBUG)
    s, p = handle_detect(body_of(), JSON_CT, ON, fetcher=_stub())
    assert s == 200 and p["pages"][0]["detections"][0]["text"] == "URL-QR"
    out = capfd.readouterr()
    channels = to_json(p) + caplog.text + out.out + out.err
    for secret in CANARIES:
        assert secret not in channels
    assert "input=url" in caplog.text and f"bytes={len(PDF)}" in caplog.text
    handle_detect(PDF, "application/pdf", ON)
    assert "input=body" in caplog.text


def test_the_response_schema_is_unchanged_by_url_input():
    _, p = handle_detect(body_of(), JSON_CT, ON, fetcher=fetcher_returning(PDF))
    _, q = handle_detect(PDF, "application/pdf", ON)
    assert set(p) == set(q) and p["schema_version"] == "1.1"


# ------------------------------------------------------------------------------------- Azure entry point
azf = pytest.importorskip("azure.functions")


def _post(url, body, ctype=JSON_CT):
    import function_app
    req = azf.HttpRequest(method="POST", url=url, body=body, headers={"content-type": ctype})
    return function_app.detect._function.get_user_function()(req)


def test_function_route_switch_off_by_default_and_on_with_the_setting(monkeypatch, caplog, capfd):
    monkeypatch.setenv("BD_ISOLATE", "0")
    monkeypatch.delenv("BD_ENABLE_URL_INPUT", raising=False)
    r = _post("/api/detect", body_of())
    assert r.status_code == 400 and json.loads(r.get_body())["error"]["code"] == "url_input_not_enabled"
    monkeypatch.setenv("BD_ENABLE_URL_INPUT", "1")
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    monkeypatch.setattr(fetch_url, "fetch", lambda url, cfg: PDF)
    r = _post("/api/detect?pii=email", body_of())
    body = json.loads(r.get_body())
    assert r.status_code == 200 and body["pages"][0]["detections"][0]["text"] == "URL-QR"
    assert body["pii"]["requested_types"] == ["email"]
    assert r.headers["Cache-Control"] == "no-store"
    out = capfd.readouterr()
    assert not [s for s in CANARIES if s in r.get_body().decode() + caplog.text + out.out + out.err]


def test_function_route_pdf_upload_is_unchanged(monkeypatch):
    monkeypatch.setenv("BD_ISOLATE", "0")
    r = _post("/api/detect", PDF, "application/pdf")
    assert r.status_code == 200


def test_no_route_was_added_for_url_input():
    from test_api import _builders
    assert {fb.get_trigger().route for fb in _builders()} == {"api/detect", "api/health", "ui", "api/storage/files",
                                                              "api/storage/detect"}


# ------------------------------------------------------------------------------------- import boundary
def _imported(path: Path):
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            for a in n.names:
                yield a.name, []
        elif isinstance(n, ast.ImportFrom):
            yield "." * n.level + (n.module or ""), [a.name for a in n.names]


def _touches_fetch_url(mod: str, names: list[str]) -> bool:
    return "fetch_url" in mod.split(".") or "fetch_url" in names


def test_only_the_http_handler_imports_fetch_url():
    users = []
    for path in SRC.rglob("*.py"):
        if any(_touches_fetch_url(m, n) for m, n in _imported(path)):
            users.append(path.relative_to(SRC).as_posix())
    assert users == ["adapters/handler.py"]


def test_boundary_detector_finds_planted_imports(tmp_path):
    for i, line in enumerate(("from .adapters import fetch_url", "from .adapters.fetch_url import fetch",
                              "import barcode_detector.adapters.fetch_url", "from . import fetch_url")):
        p = tmp_path / f"m{i}.py"
        p.write_text(line + "\n")
        assert any(_touches_fetch_url(m, n) for m, n in _imported(p)), line


def test_core_and_worker_modules_import_no_network_library_and_not_the_adapters():
    net = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "requests", "httpx", "urllib3", "aiohttp"}
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC)
        if rel.parts[0] == "adapters":
            continue
        for mod, names in _imported(path):
            assert mod.lstrip(".").split(".")[0] not in net, (rel.as_posix(), mod)
            assert "adapters" not in mod.split("."), (rel.as_posix(), mod)


def test_importing_the_core_and_worker_does_not_load_fetch_url():
    code = ("import sys; sys.path.insert(0, 'src');"
            "import barcode_detector, barcode_detector.pipeline, barcode_detector.isolation, barcode_detector.pii;"
            "bad = [m for m in sys.modules if m.endswith('fetch_url')];"
            "assert not bad, bad; print('ok')")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "ok" in r.stdout, r.stderr[-300:]
