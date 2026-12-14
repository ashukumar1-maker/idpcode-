import pickle

import pytest

from barcode_detector import pii
from barcode_detector.config import Config
from barcode_detector.pii import find_pii, list_types
from barcode_detector.pii.errors import PiiLimitExceeded
from barcode_detector.pii.locate import locate
from barcode_detector.pii.request import PiiRequest
from barcode_detector.sensitive import Sensitive

SENTENCE = ("Detection is rule-based on the PDF text layer. It can miss PII, especially names and addresses, and can "
            "flag non-PII. It is not a guarantee that a document is PII-free.")


class StubLayer:
    """A TextLayer over canned text: each character is 6 pt wide, each text line 12 pt high, lines 20 pt apart."""
    usable = True

    def __init__(self, text, none_for=()):
        self.text, self.none_for, self.calls = text, set(none_for), []
        pos, self.lines = 0, []
        for part in text.split("\n"):
            if part:
                self.lines.append((pos, pos + len(part)))
            pos += len(part) + 1

    def polygon(self, start, end):
        self.calls.append((start, end))
        if start in self.none_for:
            return None
        row = max(i for i, (s, e) in enumerate(self.lines) if s <= start)
        x0, x1 = 10 + 6 * (start - self.lines[row][0]), 10 + 6 * (end - self.lines[row][0])
        y0, y1 = 20.0 * row + 10, 20.0 * row + 22
        return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


CFG = Config(isolate=False)
TEXT = "Account Number: 123456789012\nEmail: jane.doe@example.test\nnothing here"


def req(*types, raw=False):
    return PiiRequest(tuple(sorted(types)), raw)


def test_list_types_returns_14_entries_with_id_label_locale_recall_requires_keyword():
    types = list_types()
    assert len(types) == 14 and {tuple(sorted(t)) for t in types} == {("id", "label", "locale", "recall", "requires_keyword")}
    by = {t["id"]: t for t in types}
    assert by["account_number"]["requires_keyword"] is True and by["email"]["requires_keyword"] is False
    assert by["iban"]["locale"] == "INTL" and by["street_address"]["recall"] == "lower"


def test_limitations_is_the_exact_fr20_sentence():
    assert pii.LIMITATIONS == SENTENCE


def test_ruleset_version_exposed():
    assert pii.RULESET_VERSION == "r1"


def test_payload_contains_no_values():
    blob = repr(list_types())
    assert "123" not in blob and "@" not in blob


def test_candidate_with_polygon_becomes_polygon_pt_and_bbox_pt_dict():
    from barcode_detector.pii.engine import Candidate
    layer = StubLayer("abcdefghij")
    poly, bbox = locate(layer, 0, Candidate("t", 2, 5, 0.9, ("pattern",), "cde"))
    assert poly == [[22, 10], [40, 10], [40, 22], [22, 22]] and bbox == {"x": 22, "y": 10, "width": 18, "height": 12}


def test_candidate_with_no_polygon_is_dropped():
    from barcode_detector.pii.engine import Candidate
    assert locate(StubLayer("abcdefghij", none_for=[2]), 0, Candidate("t", 2, 5, 0.9, ("pattern",), "cde")) is None


def test_line_offsets_are_translated_to_page_text_indices():
    from barcode_detector.pii.engine import Candidate
    layer = StubLayer("xx\nabcdefghij")
    locate(layer, 3, Candidate("t", 2, 5, 0.9, ("pattern",), "cde"))
    assert layer.calls == [(5, 8)]


def test_precision_is_0_01():
    from barcode_detector.pii.engine import Candidate

    class Fine(StubLayer):
        def polygon(self, start, end):
            return [[1.01, 2.02], [3.03, 2.02], [3.03, 4.04], [1.01, 4.04]]
    _, bbox = locate(Fine("abc"), 0, Candidate("t", 0, 3, 0.9, ("pattern",), "abc"))
    assert bbox == {"x": 1.01, "y": 2.02, "width": 2.02, "height": 2.02}


def test_value_masked_is_sensitive_and_masked_per_rule():
    out = find_pii(StubLayer(TEXT), 4, req("account_number", "email"), CFG)
    by = {m["pii_type"]: m for m in out}
    assert isinstance(by["account_number"]["value_masked"], Sensitive)
    assert by["account_number"]["value_masked"].reveal() == "********9012"
    assert by["email"]["value_masked"].reveal() == "****.***@*******.test"


def test_raw_value_key_absent_unless_raw_requested():
    assert all("value" not in m for m in find_pii(StubLayer(TEXT), 1, req("account_number", "email"), CFG))


def test_raw_value_present_and_sensitive_when_requested():
    out = find_pii(StubLayer(TEXT), 1, req("account_number", raw=True), CFG)
    assert isinstance(out[0]["value"], Sensitive) and out[0]["value"].reveal() == "123456789012"


def test_result_has_type_polygon_bbox_confidence_evidence_source_textlayer():
    (m,) = find_pii(StubLayer(TEXT), 7, req("account_number"), CFG)
    assert set(m) == {"page", "pii_type", "polygon_pt", "bbox_pt", "confidence", "evidence", "value_masked", "source"}
    assert m["page"] == 7 and m["source"] == "textlayer" and m["evidence"] == ["pattern", "keyword"]
    assert len(m["polygon_pt"]) == 4 and set(m["bbox_pt"]) == {"x", "y", "width", "height"} and m["confidence"] == 0.65


def test_results_sorted_by_bbox_y_x_type_start():
    text = "Email: b@example.test a@example.test\nAccount 123456 and 654321"
    out = find_pii(StubLayer(text), 1, req("email", "account_number"), CFG)
    keys = [(m["bbox_pt"]["y"], m["bbox_pt"]["x"], m["pii_type"]) for m in out]
    assert keys == sorted(keys) and len(out) == 4 and out[0]["pii_type"] == "email"


def test_only_requested_types_are_scanned():
    out = find_pii(StubLayer(TEXT), 1, req("email"), CFG)
    assert {m["pii_type"] for m in out} == {"email"}


def test_line_longer_than_cap_raises_the_constant_limit_error():
    with pytest.raises(PiiLimitExceeded) as e:
        find_pii(StubLayer("Account 123456789012"), 1, req("account_number"), Config(pii_max_line_chars=10))
    assert str(e.value) == "pii_limit_exceeded"


def test_more_than_500_matches_raises_the_limit_error_with_no_partial_result():
    text = "\n".join(f"u{i:04d}@example.test" for i in range(501))
    assert len(find_pii(StubLayer("\n".join(text.split("\n")[:500])), 1, req("email"), CFG)) == 500
    with pytest.raises(PiiLimitExceeded):
        find_pii(StubLayer(text), 1, req("email"), CFG)
    with pytest.raises(PiiLimitExceeded):
        find_pii(StubLayer(text), 1, req("email"), Config(pii_max_matches_per_page=3))


def test_dropped_spans_do_not_count_toward_the_cap():
    text = "\n".join(f"u{i:04d}@example.test" for i in range(4))
    assert len(find_pii(StubLayer(text, none_for=[0, 19]), 1, req("email"), Config(pii_max_matches_per_page=2))) == 2


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from _strings(v)
    elif isinstance(node, (list, tuple)):
        for v in node:
            yield from _strings(v)


def test_no_raw_string_is_kept_when_raw_not_requested():
    raw = "123456789012"
    out = find_pii(StubLayer(TEXT), 1, req("account_number"), CFG)
    assert not any(raw in s or "9012" in s for s in _strings(out))
    assert "9012" not in repr(out) and "9012" not in str(out)


def test_matches_survive_pickle_for_the_worker_pipe():
    out = find_pii(StubLayer(TEXT), 1, req("account_number", raw=True), CFG)
    back = pickle.loads(pickle.dumps(out))
    assert back[0]["value"].reveal() == "123456789012"
