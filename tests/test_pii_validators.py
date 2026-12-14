import ast
import inspect

import pytest

from barcode_detector.pii import validators as v

# Public test card numbers (payment-network documentation) of 13 to 19 digits.
LUHN_OK = ["4111111111111111", "5555555555554444", "378282246310005", "6011111111111117", "4222222222222",
           "4000056655665556", "3530111333300000", "6200000000000005", "4111 1111 1111 1111", "4111-1111-1111-1111",
           "6759649826438453", "6799990100000000019"]

# Registry example IBANs (ISO 13616 / SWIFT published examples), electronic and print forms.
IBANS = ["GB82WEST12345698765432", "DE89370400440532013000", "FR1420041010050500013M02606", "NL91ABNA0417164300",
         "ES9121000418450200051332", "IT60X0542811101000000123456", "BE68539007547034", "CH9300762011623852957",
         "AT611904300234573201", "NO9386011117947", "PL61109010140000071219812874", "SE4550000000058398257466",
         "DK5000400440116243", "FI2112345600000785", "IE29AIBK93115212345678", "PT50000201231234567890154",
         "GB82 WEST 1234 5698 7654 32"]


def _aba_check(first8: str) -> str:
    d = [int(c) for c in first8]
    total = 3 * (d[0] + d[3] + d[6]) + 7 * (d[1] + d[4] + d[7]) + (d[2] + d[5])
    return str((10 - total % 10) % 10)


def test_luhn_accepts_published_test_numbers_13_to_19_digits():
    assert all(v.luhn(n) for n in LUHN_OK)
    assert {len(n.replace(" ", "").replace("-", "")) for n in LUHN_OK} >= {13, 15, 16, 19}


def test_luhn_rejects_a_single_changed_digit_in_each_position():
    base = "4111111111111111"
    for i in range(len(base)):
        changed = base[:i] + str((int(base[i]) + 1) % 10) + base[i + 1:]
        assert not v.luhn(changed)


def _luhn_complete(prefix: str) -> str:
    total = 0
    for i, ch in enumerate(reversed(prefix)):
        d = int(ch)
        if i % 2 == 0:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return prefix + str((10 - total % 10) % 10)


def test_luhn_rejects_lengths_12_and_20():
    for n in (12, 13, 19, 20):                 # Luhn-valid by construction at every length
        value = _luhn_complete("4" * (n - 1))
        assert v.luhn(value) == (13 <= n <= 19)


def test_validator_never_raises_on_non_digits():
    for fn in v.VALIDATORS.values():
        for junk in ["", "abc", "12ab34", "\u0663\u0664" * 8, "4111 11x1 1111 1111", "%%%%", " ", "9" * 5000]:
            assert fn(junk) in (True, False)


def test_aba_accepts_generated_valid_numbers():
    for prefix in ["12345678", "21000012", "30000001", "99887766", "10203040"]:
        assert v.aba(prefix + _aba_check(prefix))


def test_aba_rejects_wrong_check_digit_and_wrong_length():
    good = "12345678" + _aba_check("12345678")
    bad = good[:-1] + str((int(good[-1]) + 1) % 10)
    assert not v.aba(bad) and not v.aba(good[:-1]) and not v.aba(good + "0") and not v.aba("000000000")


def test_iban_accepts_published_example_ibans_for_at_least_ten_countries():
    assert all(v.iban(i) for i in IBANS)
    assert len({i[:2] for i in IBANS}) >= 10


def test_iban_rejects_bad_check_digits():
    for i in IBANS[:8]:
        bad = i[:2] + ("00" if i[2:4] != "00" else "01") + i[4:]
        assert not v.iban(bad)
    assert not v.iban("GB82WEST12345698765433")


def test_iban_rejects_wrong_length_for_country_and_unknown_country():
    assert not v.iban("GB82WEST1234569876543")        # one short
    assert not v.iban("GB82WEST123456987654320")      # one long
    assert not v.iban("ZZ82WEST12345698765432")


def test_every_iban_table_entry_is_self_consistent():
    assert len(v.IBAN_LENGTHS) >= 60
    for cc, n in v.IBAN_LENGTHS.items():
        assert len(cc) == 2 and cc.isalpha() and cc.isupper() and 15 <= n <= 34


def test_ssn_rejects_area_000_666_900_to_999_group_00_serial_0000():
    assert v.ssn("123-45-6789")
    for bad in ["000-12-3456", "666-12-3456", "900-12-3456", "999-12-3456", "123-00-4567", "123-45-0000"]:
        assert not v.ssn(bad)
    assert v.ssn("665-12-3456") and v.ssn("899-12-3456") and not v.ssn("123-45-678")


def test_ssn_accepts_generated_structurally_valid_values():
    assert all(v.ssn(f"{a:03d}-{g:02d}-{s:04d}") for a, g, s in [(1, 1, 1), (665, 99, 9999), (899, 10, 1234)])


def test_itin_requires_leading_9_and_listed_middle_digits():
    for mid in [50, 55, 65, 70, 88, 90, 92, 94, 99]:
        assert v.itin(f"912-{mid:02d}-1234")
    for mid in [49, 66, 69, 89, 93, 0]:
        assert not v.itin(f"912-{mid:02d}-1234")
    assert not v.itin("812-70-1234")


def test_ein_requires_a_listed_prefix():
    assert v.ein("12-3456789") and v.ein("01-2345678") and v.ein("99-1234567")
    for bad in ["00-1234567", "07-1234567", "09-1234567", "17-1234567", "28-1234567", "69-1234567", "70-1234567",
                "89-1234567", "96-1234567", "97-1234567"]:
        assert not v.ein(bad)
    assert not v.ein("12-345678")


def test_ssn_tax_id_dispatches_on_shape():
    assert v.ssn_tax_id("123-45-6789") and v.ssn_tax_id("12-3456789") and v.ssn_tax_id("123456789")
    assert not v.ssn_tax_id("000-45-6789") and not v.ssn_tax_id("000-00-0000")
    assert not v.ssn_tax_id("12345678") and not v.ssn_tax_id("123-456-789")
    assert v.ssn_tax_id("912-70-1234")   # not an SSN (area 9xx) but a structurally valid ITIN


def test_nanp_requires_area_and_exchange_first_digit_2_to_9_and_10_digits_or_leading_1():
    assert v.nanp("(212) 555-0123") and v.nanp("212-555-0123") and v.nanp("212.555.0123")
    assert v.nanp("+1 212 555 0123") and v.nanp("1-212-555-0123") and v.nanp("2125550123")
    for bad in ["055-555-0123", "155-555-0123", "212-055-0123", "212-155-0123", "212-555-012", "255-555-01234",
                "2-212-555-0123", "+2 212 555 0123"]:
        assert not v.nanp(bad)


def test_dob_accepts_calendar_valid_dates_1900_to_2099_including_leap_day():
    for s in ["01/31/1985", "12-31-2099", "1900-01-01", "2024-02-29", "Mar 5, 1971", "March 5, 1971", "Feb 29, 2000",
              "02/29/1996"]:
        assert v.dob(s), s


def test_dob_rejects_feb_30_month_13_year_1899_and_2100():
    for s in ["02/30/1990", "13/01/1990", "12/31/1899", "01/01/2100", "2023-02-29", "02/29/1900", "Foo 5, 1971",
              "04/31/1990", "00/10/1990", "01/00/1990"]:
        assert not v.dob(s), s


def test_dob_has_no_clock_dependency():
    src = inspect.getsource(v)
    tree = ast.parse(src)
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not imported & {"datetime", "time", "random", "os", "logging"}
    assert v.dob("01/01/2050")   # a future date is intentionally still a valid candidate


def test_validators_mapping_is_immutable_and_names_resolve():
    with pytest.raises(TypeError):
        v.VALIDATORS["x"] = lambda s: True
    assert set(v.VALIDATORS) == {"luhn", "aba", "iban", "ssn_tax_id", "nanp", "dob"}
