import pytest

from barcode_detector.pii import engine
from barcode_detector.pii.registry import RULES
from pii_rule_fixtures import FIXTURES

BY_ID = {r.id: r for r in RULES}


def _scan(rule_id, line):
    return engine.scan_line(line, [BY_ID[rule_id]])


def _cases(kind):
    return [(t, item) for t, f in FIXTURES.items() for item in f[kind]]


@pytest.mark.parametrize("rule_id,item", _cases("pos"), ids=lambda x: x if isinstance(x, str) else None)
def test_positive_fixture_reports_the_expected_raw_value(rule_id, item):
    line, expected = item
    found = [c.raw for c in _scan(rule_id, line)]
    assert expected in found, (rule_id, line, found)


@pytest.mark.parametrize("rule_id,line", _cases("neg"), ids=lambda x: x if isinstance(x, str) and len(x) < 12 else None)
def test_negative_fixture_produces_no_match(rule_id, line):
    assert _scan(rule_id, line) == [], (rule_id, line)


def test_fixtures_cover_every_rule_with_at_least_two_positive_and_two_negative_cases():
    assert set(FIXTURES) == set(BY_ID)
    for t, f in FIXTURES.items():
        assert len(f["pos"]) >= 2 and len(f["neg"]) >= 2, t


def test_checksum_plus_keyword_scores_above_checksum_above_pattern_only_for_cards():
    both = _scan("payment_card", "Visa 4111 1111 1111 1111")[0].confidence
    chk = _scan("payment_card", "4111 1111 1111 1111")[0].confidence
    assert both > chk >= 0.5


def test_bare_zip_is_below_the_emit_floor_but_context_raises_it():
    assert _scan("postal_code", "Total 94105") == []
    (c,) = _scan("postal_code", "Oakland, CA 94105")
    assert "context" in c.evidence and "keyword" not in c.evidence


def test_card_number_after_account_is_also_an_account_number_on_the_same_span():
    line = "Account 4111111111111111"
    got = engine.scan_line(line, [BY_ID["payment_card"], BY_ID["account_number"]])
    assert sorted(c.pii_type for c in got) == ["account_number", "payment_card"]
    assert len({(c.start, c.end) for c in got}) == 1


def test_nine_digits_valid_as_routing_and_after_account_give_two_matches():
    got = engine.scan_line("Account 123456780", [BY_ID["routing_number"], BY_ID["account_number"]])
    assert sorted(c.pii_type for c in got) == ["account_number", "routing_number"]


def test_no_dictionary_or_wordlist_is_used_for_names():
    rule = BY_ID["person_name"]
    assert rule.keyword_required and rule.recall == "lower"
    assert "John" not in rule.pattern.pattern and "Smith" not in rule.pattern.pattern
    assert not any(k[:1].isupper() for k in rule.keywords)       # label words only, lower case
    assert len(rule.keywords) <= 12


def test_premasked_is_allowed_only_for_ssn_and_account_rules():
    assert {r.id for r in RULES if r.allow_premasked} == {"account_number", "ssn_tax_id"}
    assert [c.raw for c in _scan("ssn_tax_id", "SSN XXX-XX-6789")] == ["XXX-XX-6789"]
    assert _scan("payment_card", "Card XXXX1111") == []
