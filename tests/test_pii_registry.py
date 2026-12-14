import dataclasses
import re

import pytest

from barcode_detector.pii import registry
from barcode_detector.pii.registry import RULES, RULESET_VERSION, PiiRule, compile_pattern, fingerprint
from barcode_detector.pii.validators import VALIDATORS

IDS_IN_ORDER = ["account_number", "bank_loan_number", "ssn_tax_id", "payment_card", "routing_number", "iban", "phone",
                "email", "date_of_birth", "drivers_license", "passport", "postal_code", "street_address",
                "person_name"]

# Pins the current rule set. Changing any rule requires changing RULESET_VERSION and this value together.
PINNED_VERSION = "r1"
PINNED_FINGERPRINT = "989ff0d8633b73253e10831da63755aba3290bdb8901091cc074bf29490d75b8"


def _rule(**kw):
    base = dict(id="x_rule", label="X", locale="US", recall="higher", pattern=compile_pattern(r"\d{4}"))
    base.update(kw)
    return PiiRule(**base)


def test_rule_is_frozen_with_architecture_fields():
    names = {f.name for f in dataclasses.fields(PiiRule)}
    assert {"id", "label", "locale", "recall", "pattern", "value_group", "keywords", "keyword_window",
            "keyword_required", "context", "validator", "base", "keyword_bonus", "checksum_bonus",
            "premasked_factor", "emit_floor", "allow_premasked"} <= names
    with pytest.raises(dataclasses.FrozenInstanceError):
        RULES[0].base = 0.1


def test_pattern_is_compiled_ascii_with_alnum_boundary_lookarounds():
    for r in RULES:
        assert isinstance(r.pattern, re.Pattern) and r.pattern.flags & re.ASCII, r.id
        assert r.pattern.pattern.startswith("(?<![A-Za-z0-9])") and "(?![A-Za-z0-9])" in r.pattern.pattern, r.id
        assert r.value_group in r.pattern.groupindex


@pytest.mark.parametrize("bad", [dict(id="Bad"), dict(id="1x"), dict(id="a-b"), dict(id=""), dict(locale="EU"),
                                 dict(recall="high"), dict(context="anywhere"), dict(base=1.5), dict(emit_floor=-0.1),
                                 dict(keyword_window=0), dict(keyword_evidence="hint")])
def test_id_format_locale_recall_and_ranges_are_enforced(bad):
    with pytest.raises(ValueError):
        _rule(**bad)


def test_unknown_validator_name_is_rejected_at_construction():
    with pytest.raises(ValueError):
        _rule(validator="no_such_validator")
    assert _rule(validator="luhn").validator == "luhn"


def test_fingerprint_is_stable_and_changes_when_a_field_changes():
    assert fingerprint(RULES) == fingerprint(tuple(RULES))
    changed = (dataclasses.replace(RULES[0], base=RULES[0].base + 0.01),) + RULES[1:]
    assert fingerprint(changed) != fingerprint(RULES)
    pattern_changed = (dataclasses.replace(RULES[0], pattern=compile_pattern(r"\d{7}")),) + RULES[1:]
    assert fingerprint(pattern_changed) != fingerprint(RULES)
    assert re.fullmatch(r"[0-9a-f]{64}", fingerprint(RULES))


def test_exactly_the_14_release_1_ids_in_order():
    assert [r.id for r in RULES] == IDS_IN_ORDER


def test_ids_unique_and_match_pattern():
    ids = [r.id for r in RULES]
    assert len(ids) == len(set(ids))
    assert all(re.fullmatch(r"[a-z][a-z0-9_]*", i) for i in ids)


def test_every_validator_name_resolves():
    for r in RULES:
        assert r.validator is None or r.validator in VALIDATORS, r.id


def test_locale_is_us_except_iban_intl():
    assert {r.id: r.locale for r in RULES if r.locale != "US"} == {"iban": "INTL"}


def test_recall_labels_follow_the_prd_table():
    lower = {r.id for r in RULES if r.recall == "lower"}
    assert lower == {"street_address", "person_name"}
    assert {r.recall for r in RULES} <= {"higher", "medium", "lower"}


def test_rules_collection_is_an_immutable_tuple():
    assert isinstance(RULES, tuple) and isinstance(registry.RULES, tuple)


def test_ruleset_fingerprint_is_pinned_to_the_ruleset_version():
    assert RULESET_VERSION == PINNED_VERSION
    assert fingerprint(RULES) == PINNED_FINGERPRINT
