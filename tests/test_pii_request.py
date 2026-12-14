import pytest

from barcode_detector.pii.registry import RULES
from barcode_detector.pii.request import PiiRequest, PiiRequestError, parse

IDS = [r.id for r in RULES]
CANARY = "ZQ-CANARY-7731-value"


def test_no_parameters_gives_OFF():
    assert parse(None) == PiiRequest.OFF and parse({}) == PiiRequest.OFF
    assert PiiRequest.OFF.types == () and PiiRequest.OFF.raw is False and not PiiRequest.OFF.active


def test_pii_list_is_split_trimmed_sorted_and_deduplicated():
    r = parse({"pii": [" phone , account_number,phone, email "]})
    assert r == PiiRequest(("account_number", "email", "phone"), False) and r.active


def test_all_expands_to_every_registry_id():
    assert parse({"pii": ["all"]}).types == tuple(sorted(IDS))
    assert len(parse({"pii": ["all"]}).types) == 14


def test_pii_raw_true_with_types_sets_raw():
    assert parse({"pii": ["email"], "pii_raw": ["true"]}) == PiiRequest(("email",), True)
    assert parse({"pii": ["email"], "pii_raw": ["false"]}) == PiiRequest(("email",), False)


def test_pii_raw_false_alone_is_OFF():
    assert parse({"pii_raw": ["false"]}) == PiiRequest.OFF


def test_unrelated_parameters_are_ignored():
    assert parse({"code": ["NOT-A-REAL-KEY"], "foo": ["x", "y"], "pii": ["email"]}).types == ("email",)
    assert parse({"code": ["NOT-A-REAL-KEY"]}) == PiiRequest.OFF


def test_request_roundtrips_through_a_plain_dict_for_the_worker():
    r = PiiRequest(("email", "phone"), True)
    assert PiiRequest.from_dict(r.to_dict()) == r
    assert PiiRequest.from_dict(None) == PiiRequest.OFF and isinstance(r.to_dict()["types"], list)


@pytest.mark.parametrize("query,code", [
    ({"pii": [""]}, "invalid_pii_option"),
    ({"pii": ["   "]}, "invalid_pii_option"),
    ({"pii": []}, "invalid_pii_option"),
    ({"pii": ["email,,phone"]}, "invalid_pii_option"),
    ({"pii": ["email,"]}, "invalid_pii_option"),
    ({"pii": ["email", "phone"]}, "invalid_pii_option"),
    ({"pii": ["email"], "pii_raw": ["true", "true"]}, "invalid_pii_option"),
    ({"pii": ["all,email"]}, "invalid_pii_option"),
    ({"pii": ["email"], "pii_raw": ["yes"]}, "invalid_pii_option"),
    ({"pii": ["email"], "pii_raw": [""]}, "invalid_pii_option"),
    ({"pii": ["email"], "pii_raw": ["TRUE"]}, "invalid_pii_option"),
    ({"pii": ["a" * 513]}, "invalid_pii_option"),
    ({"pii": ["email"], "pii_raw": ["t" * 513]}, "invalid_pii_option"),
    ({"pii": ["bogus"]}, "invalid_pii_type"),
    ({"pii": ["Account_Number"]}, "invalid_pii_type"),
    ({"pii": ["ALL"]}, "invalid_pii_type"),
    ({"pii": ["email,bogus"]}, "invalid_pii_type"),
    ({"pii_raw": ["true"]}, "pii_raw_requires_type"),
    # precedence: option-format errors, then unknown id, then raw without type
    ({"pii": ["bogus"], "pii_raw": ["maybe"]}, "invalid_pii_option"),
    ({"pii_raw": ["true", "true"]}, "invalid_pii_option"),
])
def test_errors_have_the_stable_code(query, code):
    with pytest.raises(PiiRequestError) as e:
        parse(query)
    assert e.value.code == code


@pytest.mark.parametrize("name", ["pii", "pii_raw"])
def test_error_messages_are_fixed_and_do_not_contain_the_value(name):
    for query in ({name: [CANARY]}, {"pii": [CANARY], name: [CANARY]}, {name: [CANARY, CANARY]}):
        try:
            parse(query)
        except PiiRequestError as e:
            assert CANARY not in e.message and CANARY not in str(e) and CANARY not in repr(e) and e.message
            assert e.args == (e.code,)
