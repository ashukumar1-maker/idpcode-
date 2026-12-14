from dataclasses import asdict

from barcode_detector import isolation
from barcode_detector.config import Config
from barcode_detector.isolation import detect_isolated
from barcode_detector.pii.request import PiiRequest, parse
from barcode_detector.pipeline import detect
from barcode_detector.sensitive import Sensitive
from pii_corpus import build_corpus

CORPUS = build_corpus()
RAW = parse({"pii": ["email,account_number,phone"], "pii_raw": ["true"]})


def _plain(result):
    """Result with timings removed and Sensitive values revealed, for equality checks."""
    result = {k: v for k, v in result.items() if k != "elapsed_s"}
    pages = []
    for p in result["pages"]:
        p = {k: v for k, v in p.items() if k != "elapsed_s"}
        if "matches" in p.get("pii", {}):
            p["pii"] = {**p["pii"], "matches": [{k: (v.reveal() if isinstance(v, Sensitive) else v)
                                                 for k, v in m.items()} for m in p["pii"]["matches"]]}
        pages.append(p)
    return {**result, "pages": pages}


def test_isolated_equals_inline_with_pii_requested():
    pdf = CORPUS["all_types"].pdf
    inline = detect(pdf, Config(isolate=False, enable_pii=True), RAW)
    iso = detect_isolated(pdf, Config(isolate=True, enable_pii=True), RAW)
    assert _plain(iso) == _plain(inline)
    assert iso["pages"][0]["pii"]["matches"], "expected matches"


def test_sensitive_values_survive_the_pipe_and_do_not_appear_in_repr():
    iso = detect_isolated(CORPUS["type_email"].pdf, Config(isolate=True, enable_pii=True), RAW)
    m = iso["pages"][0]["pii"]["matches"][0]
    assert isinstance(m["value"], Sensitive) and isinstance(m["value_masked"], Sensitive)
    assert "example.test" not in repr(iso) and "@" not in repr(iso["pages"][0]["pii"])


def test_prewarmed_worker_accepts_the_job_with_options():
    isolation.prewarm()
    iso = detect_isolated(CORPUS["type_email"].pdf, Config(isolate=True, enable_pii=True), RAW)
    assert iso["pages"][0]["pii"]["status"] == "checked" and iso["pii"]["requested_types"] == [
        "account_number", "email", "phone"]


def test_two_argument_detect_isolated_still_works():
    iso = detect_isolated(CORPUS["type_email"].pdf, Config(isolate=True))
    assert iso["pages"][0]["pii"] == {"status": "not_requested"} and iso["pii"]["requested_types"] == []


class _FakeProc:
    def is_alive(self):
        return False

    def kill(self):
        pass

    def join(self, t=None):
        pass


class _FakeConn:
    def __init__(self):
        self.sent, self.replies = [], [("meta", {"page_count": 1}), ("done", None)]

    def send(self, msg):
        self.sent.append(msg)

    def poll(self, t=0):
        return bool(self.replies)

    def recv(self):
        return self.replies.pop(0)

    def close(self):
        pass


def test_pii_options_are_not_part_of_the_config_dict_sent_to_the_worker(monkeypatch):
    conn = _FakeConn()
    monkeypatch.setattr(isolation, "_take", lambda: (_FakeProc(), conn))
    monkeypatch.setattr(isolation, "prewarm", lambda: None)
    detect_isolated(b"%PDF", Config(isolate=True, enable_pii=True), PiiRequest(("email",), True))
    data, cfg_dict, pii_dict = conn.sent[0]
    assert pii_dict == {"types": ["email"], "raw": True}
    assert not any(k in cfg_dict for k in ("types", "raw", "pii", "pii_types", "pii_raw"))
    assert set(cfg_dict) == set(asdict(Config()))
    conn2 = _FakeConn()
    monkeypatch.setattr(isolation, "_take", lambda: (_FakeProc(), conn2))
    detect_isolated(b"%PDF", Config(isolate=True))
    assert conn2.sent[0][2] is None
