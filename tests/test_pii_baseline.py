"""Regression guard for the 1.0 barcode output (SM-14): synthetic baseline cases, golden file, comparator."""
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

import barcode_detector
from golden import capture_baseline
from pii_baseline_cases import build_cases, differences, normalise

GOLDEN = Path(__file__).parent / "golden" / "baseline_1_0.json"

EXPECTED_CASES = ["qr_image", "code128_vector", "datamatrix_small", "pdf417", "qr_rotated_90", "other_line_ocrb",
                  "plain_text_page", "blank_page", "multi_page_mixed"]


def test_cases_are_deterministic_and_synthetic():
    first, second = build_cases(), build_cases()
    assert list(first) == EXPECTED_CASES
    assert first == second
    assert all(isinstance(v, bytes) and v.startswith(b"%PDF") for v in first.values())


def _keys(node):
    if isinstance(node, dict):
        for k, v in node.items():
            yield k
            yield from _keys(v)
    elif isinstance(node, list):
        for v in node:
            yield from _keys(v)


def test_golden_file_has_every_case_and_no_elapsed_fields():
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert list(sorted(golden)) == sorted(EXPECTED_CASES)
    assert "elapsed_s" not in set(_keys(golden))
    assert {c["schema_version"] for c in golden.values()} == {"1.0"}


def test_capture_refuses_when_schema_version_is_not_1_0(monkeypatch):
    monkeypatch.setattr(barcode_detector, "SCHEMA_VERSION", "1.1")
    with pytest.raises(SystemExit):
        capture_baseline.main()


def _golden():
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def test_comparator_detects_a_changed_coordinate():
    base = _golden()["qr_image"]
    changed = copy.deepcopy(base)
    changed["pages"][0]["detections"][0]["polygon_pt"][0][0] += 0.5
    assert differences(base, base) == []
    assert differences(base, changed) != []


def test_comparator_ignores_schema_version_and_pii_objects():
    base = _golden()["qr_image"]
    later = copy.deepcopy(base)
    later["schema_version"] = "1.1"
    later["pii"] = {"requested_types": [], "raw_values": False, "ruleset_version": "r1"}
    later["pages"][0]["pii"] = {"status": "not_requested"}
    later["pages"][0]["elapsed_s"] = 0.123
    assert differences(base, later) == []
    assert normalise(later) == normalise(base)


@pytest.fixture(scope="module")
def fresh_results():
    """All cases detected in a fresh interpreter, in capture order. pdfium caches font substitution per process, so the
    OCRB line's box width differs on a second load in one process (pre-existing); production runs one fresh worker per
    request, and the golden was captured the same way, so the comparison must not depend on test order."""
    code = ("import json, sys; sys.path[:0] = [sys.argv[1], sys.argv[2]]\n"
            "from pii_baseline_cases import build_cases\n"
            "from barcode_detector.config import Config\n"
            "from barcode_detector.pipeline import detect\n"
            "print(json.dumps({k: detect(v, Config(isolate=False)) for k, v in build_cases().items()}))\n")
    root = Path(__file__).resolve().parent.parent
    done = subprocess.run([sys.executable, "-c", code, str(root / "src"), str(root / "tests")],
                          capture_output=True, text=True, timeout=300, check=True)
    return json.loads(done.stdout)


@pytest.mark.parametrize("case", EXPECTED_CASES)
def test_output_matches_golden(case, fresh_results):
    assert differences(_golden()[case], fresh_results[case]) == []
