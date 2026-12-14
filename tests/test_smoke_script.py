"""Smoke-test logic, run in-process: the script's `call` is replaced by a fake that drives the real Function entry points
(no network), enforcing the function key the way Azure does. The run against Azure itself is staging-only."""
import importlib.util
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest

azf = pytest.importorskip("azure.functions")
from test_api import _builders  # noqa: E402

_spec = importlib.util.spec_from_file_location("smoke_test", Path(__file__).resolve().parents[1] / "scripts" / "smoke_test.py")
smoke = importlib.util.module_from_spec(_spec)
sys.modules["smoke_test"] = smoke
_spec.loader.exec_module(smoke)

KEY = "NOT-A-REAL-KEY"
ANON = {"api/health", "ui"}


def _fake_call(url, data=None, key=None, ctype="application/pdf"):
    u = urlparse(url)
    route = u.path.lstrip("/")
    fns = {fb.get_trigger().route: fb for fb in _builders()}
    fb = fns.get(route) or fns.get(route.split("?")[0])
    if fb is None:
        return 404, {}
    if route not in ANON and key != KEY:
        return 401, {}
    req = azf.HttpRequest(method="POST" if data is not None else "GET", url=url, body=data or b"",
                          headers={"content-type": ctype, "host": "localhost"})
    r = fb.get_user_function()(req)
    if r.mimetype == "image/png":      # what the script's real `call` reports for a picture: facts only, never the bytes
        return r.status_code, {"_content_type": "image/png", "_png": r.get_body()[:8] == b"\x89PNG\r\n\x1a\n"}
    try:
        return r.status_code, json.loads(r.get_body() or b"{}")
    except ValueError:
        return r.status_code, {}      # the QA page is HTML


def _run(monkeypatch, pii, qa=False):
    monkeypatch.setenv("BD_ISOLATE", "0")
    monkeypatch.delenv("BD_ENABLE_UI", raising=False)
    for name, on in (("BD_ENABLE_PII", pii), ("BD_ENABLE_QA_PAGE", qa)):
        if on:
            monkeypatch.setenv(name, "1")
        else:
            monkeypatch.delenv(name, raising=False)
    lines = []
    failures = smoke.run_checks("http://localhost:7071", KEY, qa_page=qa, pii=pii, call=_fake_call, out=lines.append)
    return failures, lines


def test_with_pii_off_expects_pii_not_enabled_and_the_removed_routes_404(monkeypatch):
    failures, lines = _run(monkeypatch, pii=False)
    assert failures == [], lines
    assert any("pii_not_enabled" in l for l in lines)
    for path in ("/api/pii-types", "/review", "/api/ui/detect", "/api/ui/labels", "/api/ui/page-image", "/static/qa.js"):
        assert any(("removed route " + path + " is not served") in l and l.startswith("PASS") for l in lines), path
    assert not any("pii-types lists" in l for l in lines)


def test_output_image_checks_run_with_and_without_pii(monkeypatch):
    for pii in (False, True):
        failures, lines = _run(monkeypatch, pii=pii)
        assert failures == [], lines
        for name in ("output=image returns a PNG picture", "output=bogus gives 400 invalid_output",
                     "dpi out of range gives 400 invalid_dpi", "a page beyond the document gives 400 invalid_page"):
            assert any(name in l and l.startswith("PASS") for l in lines), (pii, name)
        assert any("output=image with pii=email returns a PNG picture" in l for l in lines) is pii


def test_images_true_checks_run_and_a_broken_picture_is_a_failure(monkeypatch):
    failures, lines = _run(monkeypatch, pii=False)
    assert failures == [], lines
    for name in ("images=true: every ok page carries a decodable PNG", "images are absent by default",
                 "images=maybe gives 400 invalid_images", "images=true with output=image gives 400 invalid_images"):
        assert any(name in l and l.startswith("PASS") for l in lines), name
    good = smoke._image_ok
    assert smoke._image_ok(None) is False and smoke._image_ok({"data_b64": "!!!"}) is False
    assert good({"mime": "image/png", "dpi": 60, "width_px": 1, "height_px": 1, "data_b64": "AAAA"}) is False


def test_with_pii_on_all_pii_checks_pass_in_process(monkeypatch):
    failures, lines = _run(monkeypatch, pii=True)
    assert failures == [], lines
    for name in ("masked match and no raw value", "image-only page reports pii not_available",
                 "pii_raw=true returns the value", "400 invalid_pii_type", "400 pii_raw_requires_type"):
        assert any(name in l and l.startswith("PASS") for l in lines), name
    assert not any("pii-types" in l and "removed route" not in l for l in lines)


def test_qa_page_flag_expects_the_page_and_its_two_assets(monkeypatch):
    failures, lines = _run(monkeypatch, pii=True, qa=True)
    assert failures == [], lines
    assert any("QA page is served at /ui" in l for l in lines)
    assert any("/ui?asset=qa.js is served" in l and l.startswith("PASS") for l in lines)


def test_flag_mismatch_is_reported_as_failures(monkeypatch):
    monkeypatch.setenv("BD_ISOLATE", "0")
    monkeypatch.delenv("BD_ENABLE_PII", raising=False)
    monkeypatch.delenv("BD_ENABLE_UI", raising=False)
    monkeypatch.delenv("BD_ENABLE_QA_PAGE", raising=False)
    lines = []
    failures = smoke.run_checks("http://x", KEY, qa_page=False, pii=True, call=_fake_call, out=lines.append)
    assert "a synthetic text page gives a masked match and no raw value" in failures and any(l.startswith("FAIL") for l in lines)


def test_output_prints_check_names_only_never_values_or_the_key(monkeypatch):
    _, lines = _run(monkeypatch, pii=True)
    text = "\n".join(lines)
    assert KEY not in text and smoke.SYNTH_EMAIL not in text and "***" not in text
    assert all(l.startswith(("PASS ", "FAIL ")) or not l.strip() or "CHECK" in l for l in lines)


def test_main_exit_code(monkeypatch):
    monkeypatch.setattr(smoke, "run_checks", lambda *a, **k: ["x"])
    monkeypatch.setattr(sys, "argv", ["smoke_test.py", "--url", "http://x", "--key", "k"])
    assert smoke.main() == 1
    monkeypatch.setattr(smoke, "run_checks", lambda *a, **k: [])
    assert smoke.main() == 0


# --- SAS URL input (FR-26) ---------------------------------------------------------------------------------------
SAS = "https://zqsmoke.blob.core.windows.net/synthetic/smoke.pdf?sv=2024-11-04&sig=ZQSMOKESIG"


def _run_sas(monkeypatch, enabled, sas=None, fetched=None):
    from barcode_detector.adapters import fetch_url
    monkeypatch.setenv("BD_ISOLATE", "0")
    monkeypatch.delenv("BD_ENABLE_UI", raising=False)
    monkeypatch.delenv("BD_ENABLE_QA_PAGE", raising=False)
    monkeypatch.delenv("BD_ENABLE_PII", raising=False)
    if enabled:
        monkeypatch.setenv("BD_ENABLE_URL_INPUT", "1")
    else:
        monkeypatch.delenv("BD_ENABLE_URL_INPUT", raising=False)
    if fetched is None:
        fetched = smoke.pii_pdf()
    from test_fetch_url import Getter, Resp, resolver_for
    real = fetch_url.fetch      # the real validation runs; only the DNS lookup and the HTTPS GET are stubbed
    monkeypatch.setattr(fetch_url, "fetch", lambda url, cfg: real(url, cfg, resolver=resolver_for("20.60.1.2"),
                                                                  get=Getter(Resp(chunks=[fetched]))))
    lines = []
    failures = smoke.run_checks("http://localhost:7071", KEY, call=_fake_call, out=lines.append, sas_url=sas)
    return failures, lines


def test_without_sas_url_the_switch_is_expected_off(monkeypatch):
    failures, lines = _run_sas(monkeypatch, enabled=False)
    assert failures == [], lines
    assert any("url input is off" in l and l.startswith("PASS") and "url_input_not_enabled" not in l for l in lines)
    assert not any("SAS" in l for l in lines)


def test_without_sas_url_an_enabled_switch_is_reported(monkeypatch):
    failures, lines = _run_sas(monkeypatch, enabled=True)
    assert any("url input is off" in f for f in failures)


def test_a_legacy_deployment_answering_415_counts_as_off():
    calls = []

    def legacy(url, data=None, key=None, ctype="application/pdf"):
        calls.append(ctype)
        if ctype == "application/json":
            return 415, {"error": {"code": "unsupported_media_type"}}
        return _fake_call(url, data, key, ctype)
    lines = []
    failures = smoke.run_checks("http://localhost:7071", KEY, call=legacy, out=lines.append)
    assert not any("url input" in f for f in failures) and "application/json" in calls


def test_with_sas_url_the_switch_on_checks_pass_and_the_sas_is_never_printed(monkeypatch):
    failures, lines = _run_sas(monkeypatch, enabled=True, sas=SAS)
    assert failures == [], lines
    for name in ("url input: a host outside the allow-list is refused", "url input: a malformed body is refused",
                 "url input: the SAS URL is fetched and processed", "url input: the SAS URL is not echoed",
                 "url input: output=image returns a PNG picture",
                 "url input: images=true embeds a decodable PNG per ok page"):
        assert any(name in l and l.startswith("PASS") for l in lines), name
    text = "\n".join(lines)
    assert "ZQSMOKESIG" not in text and "zqsmoke" not in text and SAS not in text


def test_with_sas_url_and_the_switch_off_the_checks_fail(monkeypatch):
    failures, lines = _run_sas(monkeypatch, enabled=False, sas=SAS)
    assert any(f.startswith("url input") for f in failures)
    assert "ZQSMOKESIG" not in "\n".join(lines)


def test_sas_url_flag_is_passed_through_main(monkeypatch):
    seen = {}
    monkeypatch.setattr(smoke, "run_checks", lambda *a, **k: seen.update(k=k, a=a) or [])
    monkeypatch.setattr(sys, "argv", ["smoke_test.py", "--url", "http://x", "--key", "k", "--sas-url", SAS])
    assert smoke.main() == 0 and SAS in (list(seen["a"]) + list(seen["k"].values()))
    monkeypatch.setattr(sys, "argv", ["smoke_test.py", "--url", "http://x", "--key", "k"])
    assert smoke.main() == 0 and SAS not in (list(seen["a"]) + list(seen["k"].values()))
