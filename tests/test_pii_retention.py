import os
import tempfile

import pytest

import pii_canary as c
from barcode_detector import pii as pii_pkg
from barcode_detector.adapters.handler import handle_detect
from barcode_detector.config import Config


def _listing(path):
    return sorted(os.listdir(path))


@pytest.mark.parametrize("isolate", [False, True], ids=["inline", "isolated"])
def test_no_files_are_left_behind_by_a_pii_request(isolate, tmp_path, monkeypatch):
    work, temp = tmp_path / "cwd", tmp_path / "tmp"
    work.mkdir()
    temp.mkdir()
    monkeypatch.chdir(work)
    for var in ("TMP", "TEMP", "TMPDIR"):
        monkeypatch.setenv(var, str(temp))
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    status, body = handle_detect(c.canary_pdf(), "application/pdf", Config(isolate=isolate, enable_pii=True),
                                 query={"pii": ["all"], "pii_raw": ["true"]})
    assert status == 200 and body["pages"][0]["pii"]["status"] == "checked"
    assert _listing(work) == [] and _listing(temp) == []


def test_request_options_are_not_stored_on_any_module_or_config():
    cfg = Config(isolate=False, enable_pii=True)
    before = dict(vars(pii_pkg)), repr(cfg)
    s1, first = handle_detect(c.canary_pdf(), "application/pdf", cfg, query={"pii": ["all"], "pii_raw": ["true"]})
    assert first["pii"]["requested_types"] and first["pii"]["raw_values"] is True
    s2, second = handle_detect(c.canary_pdf(), "application/pdf", cfg)
    assert second["pages"][0]["pii"] == {"status": "not_requested"}
    assert second["pii"] == {"requested_types": [], "raw_values": False, "ruleset_version": "r1"}
    assert (dict(vars(pii_pkg)), repr(cfg)) == before


def test_two_different_requests_do_not_influence_each_other():
    cfg = Config(isolate=False, enable_pii=True)
    _, a = handle_detect(c.canary_pdf(), "application/pdf", cfg, query={"pii": ["email"]})
    _, b = handle_detect(c.canary_pdf(), "application/pdf", cfg, query={"pii": ["phone"]})
    _, a2 = handle_detect(c.canary_pdf(), "application/pdf", cfg, query={"pii": ["email"]})
    kinds = lambda r: {m["pii_type"] for m in r["pages"][0]["pii"]["matches"]}
    assert kinds(a) == {"email"} and kinds(b) == {"phone"} and kinds(a2) == {"email"}
