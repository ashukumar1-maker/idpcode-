import pytest

from barcode_detector.adapters.handler import to_json
from barcode_detector.config import Config
from barcode_detector.pii import parse
from barcode_detector.pipeline import detect
from pii_corpus import dense_page_pdf

EMAIL = parse({"pii": ["email"]})
RESPONSE_BYTES_BOUND = 400_000       # recorded bound for 500 masked matches on one page (measured value in the evidence log)


@pytest.fixture(scope="module")
def at_cap():
    return detect(dense_page_pdf(500), Config(isolate=False, enable_pii=True), EMAIL)


def test_exactly_500_matches_on_a_page_are_returned(at_cap):
    page = at_cap["pages"][0]
    assert page["status"] == "ok" and page["pii"]["status"] == "checked" and len(page["pii"]["matches"]) == 500


def test_501_matches_trip_the_cap_with_no_partial_matches():
    r = detect(dense_page_pdf(501), Config(isolate=False, enable_pii=True), EMAIL)
    assert r["pages"][0]["pii"] == {"status": "error", "error_code": "pii_limit_exceeded"} and r["complete"] is False


def test_response_size_with_500_matches_is_below_a_recorded_bound(at_cap):
    size = len(to_json(at_cap).encode("utf-8"))
    assert size < RESPONSE_BYTES_BOUND
