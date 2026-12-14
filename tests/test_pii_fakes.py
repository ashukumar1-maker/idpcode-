import re

import pytest

from barcode_detector.pii import validators as v
from pii_fakes import NAMES, TEMPLATES, TYPES, make_fakes


def test_each_fake_passes_its_validator():
    for seed in range(40):
        f = make_fakes(seed)
        assert v.luhn(f["payment_card"]) and v.aba(f["routing_number"]) and v.iban(f["iban"])
        assert v.ssn(f["ssn_tax_id"]) and v.nanp(f["phone"]) and v.dob(f["date_of_birth"])
        assert re.fullmatch(r"\d{5}", f["postal_code"])


def test_fakes_are_deterministic_for_a_seed_and_distinct_per_type():
    assert make_fakes(3) == make_fakes(3) and make_fakes(3) != make_fakes(4)
    f = make_fakes(0)
    assert set(f) == set(TYPES) == set(TEMPLATES) and len(set(f.values())) == 14


def test_names_come_from_a_fixed_synthetic_list():
    assert all(make_fakes(s)["person_name"] in NAMES for s in range(20))


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_fakes_carry_no_real_issuer_or_bank_data(seed):
    f = make_fakes(seed)
    assert f["payment_card"].replace(" ", "").startswith("411111")
    assert f["email"].endswith("@example.test") and "555-01" in f["phone"] and f["iban"].replace(" ", "")[4:8] == "WEST"
