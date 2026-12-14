import re

import pytest

import pii_canary as c
from barcode_detector.pii import engine, validators as v
from barcode_detector.pii.registry import RULES
from pii_fakes import TEMPLATES, TYPES


def test_every_type_has_a_fixed_fake_value_with_unique_raw_separator_free_and_masked_renderings():
    assert set(c.VALUES) == set(TYPES) and len(set(c.VALUES.values())) == 14
    for t in TYPES:
        raw, compact, masked = c.VALUES[t], c.compact(c.VALUES[t]), c.simple_mask(c.VALUES[t])
        assert masked != raw and len(masked) == len(raw) and sum(ch.isalnum() and ch != "*" for ch in masked) <= 4
        assert compact in c.renderings([t]) and masked in c.renderings([t])


def test_no_rendering_is_a_substring_of_another_type_s_renderings():
    for a in TYPES:
        for b in TYPES:
            if a == b:
                continue
            for ra in c.renderings([a]):
                assert not any(ra in rb for rb in c.renderings([b])), (a, b)


def test_values_are_valid_for_their_validators_so_the_detector_will_find_them():
    assert v.luhn(c.VALUES["payment_card"]) and v.aba(c.VALUES["routing_number"]) and v.iban(c.VALUES["iban"])
    assert v.ssn_tax_id(c.VALUES["ssn_tax_id"]) and v.nanp(c.VALUES["phone"]) and v.dob(c.VALUES["date_of_birth"])
    for t in TYPES:
        line = TEMPLATES[t].format(v=c.VALUES[t])
        got = [x for x in engine.scan_line(line, list(RULES)) if x.pii_type == t]
        assert [x.raw for x in got] == [c.VALUES[t]], t


def test_masked_renderings_come_from_an_independent_simple_function_not_the_production_masker():
    import inspect
    from barcode_detector.pii import masking
    assert c.simple_mask is not masking.mask and "masking" not in inspect.getsource(c)
    assert c.simple_mask("4111 1111 1111 1111") == "**** **** **** 1111" == masking.mask("4111 1111 1111 1111")


def test_a_canary_file_name_constant_exists():
    assert re.fullmatch(r"canary-statement-ZQ\d+\.pdf", c.FILE_NAME)
    assert c.canary_pdf().startswith(b"%PDF")
