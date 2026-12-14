import dataclasses
import re

import pytest

from barcode_detector.pii import engine
from barcode_detector.pii.registry import PiiRule, compile_pattern

CARD = r"\d{4}(?: ?\d{4}){3}"


def rule(**kw) -> PiiRule:
    base = dict(id="t_card", label="Test card", locale="US", recall="higher",
                pattern=compile_pattern(CARD, numeric=True), validator="luhn", keywords=("card",),
                keyword_window=40, keyword_required=False, base=0.40, keyword_bonus=0.25, checksum_bonus=0.30,
                emit_floor=0.0)
    base.update(kw)
    return PiiRule(**base)


GOOD = "4111111111111111"
GOOD_SPACED = "4111 1111 1111 1111"
BAD = "4111111111111112"


def scan(line, *rules):
    return engine.scan_line(line, list(rules))


def test_fold_preserves_length_for_nbsp_and_unicode_dashes_and_minus():
    sample = "a\u00a0b\u2010c\u2011d\u2012e\u2013f\u2014g\u2015h\u2212i\u2019j\u2018k\U0001F600\u00e9 z"
    out = engine.fold(sample)
    assert len(out) == len(sample)
    assert out.startswith("a b-c-d-e-f-g-h-i'j'k")


def test_fold_property_over_unicode_sample():
    for cp in list(range(0x20, 0x250)) + list(range(0x2000, 0x2070)) + [0xFF0D, 0xFE58, 0xFE63, 0xFFFF]:
        s = "x" + chr(cp) + "y"
        assert len(engine.fold(s)) == 3


def test_match_indices_refer_to_the_original_text():
    line = "pay \u00a0 4111\u20131111\u20131111\u20131111 now"
    r = rule(pattern=compile_pattern(r"\d{4}(?:[ -]\d{4}){3}", numeric=True))
    (c,) = scan(line, r)
    assert line[c.start:c.end] == c.raw == "4111\u20131111\u20131111\u20131111"


def test_boundary_rejects_a_20_digit_run_for_a_16_digit_rule():
    assert scan("x " + "4" * 20 + " y", rule()) == []
    assert scan("x " + GOOD + "7 y", rule()) == []           # 17 digits
    assert scan("ID" + GOOD, rule()) == []                    # glued to letters
    assert len(scan("ID " + GOOD, rule())) == 1


def test_decimal_continuation_is_not_a_candidate_for_numeric_rules():
    r = rule(pattern=compile_pattern(r"\d{6,9}", numeric=True), validator=None)
    assert scan("balance 1234567.89", r) == [] and scan("balance 1,234,567", r) == []
    assert len(scan("number 1234567 ok", r)) == 1 and len(scan("number 1234567.", r)) == 1


def test_validator_failure_drops_the_candidate():
    assert scan(GOOD, rule()) and not scan(BAD, rule())


def test_candidate_has_type_span_confidence_evidence_and_raw():
    (c,) = scan("Card " + GOOD_SPACED, rule())
    assert (c.pii_type, c.start, c.end, c.raw) == ("t_card", 5, 24, GOOD_SPACED)
    assert c.confidence == 0.95 and c.evidence == ("pattern", "checksum", "keyword")
    assert GOOD_SPACED not in repr(c)           # the raw string never shows in a repr


def test_keyword_before_candidate_within_40_chars_adds_keyword_evidence():
    line = "card" + " " * 40 + GOOD
    (c,) = scan(line, rule())
    assert "keyword" in c.evidence


def test_keyword_at_distance_41_does_not_count():
    (c,) = scan("card" + " " * 41 + GOOD, rule())
    assert "keyword" not in c.evidence


def test_keyword_after_the_candidate_does_not_count():
    (c,) = scan(GOOD + " card", rule())
    assert "keyword" not in c.evidence


def test_keyword_match_is_case_insensitive_and_word_bounded():
    r = rule(keywords=("account",))
    assert "keyword" in scan("ACCOUNT " + GOOD, r)[0].evidence
    assert "keyword" not in scan("Accounting " + GOOD, r)[0].evidence
    assert "keyword" not in scan("subaccount " + GOOD, r)[0].evidence


def test_multiword_keyword_tolerates_whitespace_runs():
    r = rule(keywords=("account number",))
    assert "keyword" in scan("Account   Number: " + GOOD, r)[0].evidence


def test_cased_keywords_are_case_sensitive():
    r = rule(keywords=(), cased_keywords=("CA",), keyword_window=5)
    assert "keyword" in scan("CA " + GOOD, r)[0].evidence
    assert "keyword" not in scan("ca " + GOOD, r)[0].evidence


def test_keyword_required_drops_candidates_without_keyword():
    r = rule(keyword_required=True)
    assert scan(GOOD, r) == [] and len(scan("card " + GOOD, r)) == 1


def test_same_or_previous_line_context_is_not_enabled_in_release_1():
    r = rule(keyword_required=True, context="same_or_previous_line")
    assert scan(GOOD, r) == []          # a keyword on the previous line is a documented gap: lines are separate


def test_confidence_is_base_plus_bonuses_clamped_to_0_1_and_rounded_to_2_decimals():
    assert scan(GOOD, rule(base=0.9))[0].confidence == 1.0          # 0.9 + 0.30 clamps
    assert scan(GOOD, rule(base=0.333, checksum_bonus=0.0))[0].confidence == 0.33
    assert scan("card " + GOOD, rule(base=0.3333, checksum_bonus=0.1, keyword_bonus=0.2))[0].confidence == 0.63


def test_ordering_checksum_plus_keyword_above_checksum_above_keyword_above_pattern_only():
    both = scan("card " + GOOD, rule())[0].confidence
    chk = scan(GOOD, rule())[0].confidence
    kw = scan("card 1234 5678 9012 3456", rule(validator=None))[0].confidence
    pat = scan("1234 5678 9012 3456", rule(validator=None))[0].confidence
    assert (both, chk, kw, pat) == (0.95, 0.70, 0.65, 0.40)


def test_candidates_below_emit_floor_are_dropped():
    r = rule(validator=None, emit_floor=0.5)
    assert scan("1234 5678 9012 3456", r) == [] and len(scan("card 1234 5678 9012 3456", r)) == 1


def test_confidence_is_deterministic_for_equal_inputs():
    assert scan("card " + GOOD, rule()) == scan("card " + GOOD, rule())


def test_overlapping_candidates_of_one_type_collapse_by_validator_then_keyword_then_longer_then_earlier():
    def cand(s, e, evidence):
        return engine.Candidate("t", s, e, 0.5, evidence, "x" * (e - s))
    # validator passed beats keyword-only beats longer beats earlier
    a = cand(0, 10, ("pattern", "keyword"))
    b = cand(5, 12, ("pattern", "checksum"))
    assert engine.collapse([a, b]) == [b]
    c = cand(5, 12, ("pattern", "keyword"))
    d = cand(8, 12, ("pattern",))
    assert engine.collapse([d, c]) == [c]
    long_, short = cand(0, 10, ("pattern",)), cand(2, 8, ("pattern",))
    assert engine.collapse([short, long_]) == [long_]
    early, late = cand(0, 5, ("pattern",)), cand(3, 8, ("pattern",))
    assert engine.collapse([late, early]) == [early]
    disjoint = [cand(0, 3, ("pattern",)), cand(5, 8, ("pattern",))]
    assert engine.collapse(disjoint) == disjoint


def test_two_types_on_the_same_span_are_both_reported():
    r1 = rule()
    r2 = rule(id="t_other", validator=None, base=0.5)
    got = scan(GOOD, r1, r2)
    assert sorted(c.pii_type for c in got) == ["t_card", "t_other"]
    assert got[0].start == got[1].start and got[0].end == got[1].end


def test_the_same_type_on_the_same_span_is_reported_once():
    r = rule(keyword_pattern=compile_pattern(r"\d{16}", numeric=True))
    got = scan("card " + GOOD, r)       # both sources match the same span
    assert len(got) == 1 and got[0].start == 5


def test_candidates_never_cross_a_line():
    assert scan("4111 1111\n1111 1111", rule()) == []


def test_keyword_pattern_candidates_need_a_keyword():
    r = rule(pattern=compile_pattern(r"\d{4}-\d{4}-\d{4}-\d{4}", numeric=True),
             keyword_pattern=compile_pattern(r"\d{16}", numeric=True))
    assert scan(GOOD, r) == [] and len(scan("card " + GOOD, r)) == 1
    assert len(scan("4111-1111-1111-1111", r)) == 1


PRE = dict(pattern=compile_pattern(r"\d{6,12}", numeric=True), validator=None, keywords=("account",),
           allow_premasked=True, premasked_factor=0.8, base=0.40, keyword_bonus=0.25, emit_floor=0.5)


def test_premasked_candidate_is_reported_only_when_rule_allows_it_and_keyword_adjacent():
    assert len(scan("Account XXXX1234", rule(**PRE))) == 1
    assert scan("Account XXXX1234", rule(**{**PRE, "allow_premasked": False})) == []


def test_premasked_confidence_is_multiplied_by_the_rule_factor():
    (c,) = scan("Account XXXX1234", rule(**PRE))
    assert c.confidence == 0.52 and c.evidence == ("pattern", "keyword")
    (c2,) = scan("Account XXXX1234", rule(**{**PRE, "premasked_factor": 0.6, "emit_floor": 0.0}))
    assert c2.confidence == 0.39


def test_premasked_without_keyword_is_dropped():
    assert scan("Balance XXXX1234", rule(**PRE)) == []


@pytest.mark.parametrize("form", ["XXXX1234", "xxxx1234", "****1234", "XXX-XX-1234", "**** **** **** 1234",
                                  "XXXXXXXXX1234"])
def test_premasked_forms_are_recognised(form):
    (c,) = scan("Account " + form, rule(**PRE))
    assert c.raw == form


def test_same_input_gives_identical_output_twice():
    line = "card " + GOOD + " and card " + GOOD_SPACED
    assert scan(line, rule()) == scan(line, rule())


def test_requested_type_order_does_not_change_output():
    r1, r2 = rule(), rule(id="a_other", validator=None, base=0.5)
    line = "card " + GOOD
    assert engine.scan_line(line, [r1, r2]) == engine.scan_line(line, [r2, r1])


def test_engine_output_order_is_line_start_type():
    r1, r2 = rule(), rule(id="a_other", validator=None, base=0.5)
    out = scan(GOOD + " " + GOOD_SPACED, r1, r2)
    assert [(c.start, c.pii_type) for c in out] == sorted((c.start, c.pii_type) for c in out)


def test_engine_holds_no_state_between_calls():
    a = scan("card " + GOOD, rule())
    scan("something else 123", rule())
    assert scan("card " + GOOD, rule()) == a


def test_candidate_is_frozen():
    (c,) = scan(GOOD, rule())
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.start = 3


def test_scan_of_empty_and_non_matching_lines():
    assert scan("", rule()) == [] and scan("nothing here", rule()) == []
    assert isinstance(re.compile("x"), re.Pattern)
