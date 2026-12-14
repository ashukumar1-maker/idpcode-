import random
import string

import pytest

from barcode_detector.pii.masking import mask


@pytest.mark.parametrize("value,expected", [
    ("4111 1111 1111 1111", "**** **** **** 1111"),
    ("123-45-6789", "***-**-6789"),
    ("1234", "****"),
    ("12", "**"),
    ("a1b2", "****"),
    ("12345", "*2345"),
    ("jane.doe@example.test", "****.***@*******.test"),
    ("John Smith", "**** *mith"),
    ("", ""),
    ("--", "--"),
])
def test_mask_table(value, expected):
    assert mask(value) == expected


def test_unicode_letters_count_as_alphanumerics():
    # str.isalnum is the rule: accented letters are masked like ASCII ones
    assert mask("Éric") == "****"
    assert mask("Zoë Ångström") == "*** ****tröm"


def test_property_at_most_four_alnum_survive_and_shape_is_preserved():
    rng = random.Random(20261211)
    alphabet = string.ascii_letters + string.digits + " -./@_"
    for _ in range(500):
        value = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
        out = mask(value)
        assert len(out) == len(value)
        survivors = [c for c in out if c.isalnum()]
        assert len(survivors) <= 4
        for a, b in zip(value, out):
            if not a.isalnum():
                assert a == b                       # separators stay in place
            else:
                assert b == "*" or b == a           # alphanumerics are kept or starred
        kept = [a for a, b in zip(value, out) if a.isalnum() and b == a]
        alnum = [a for a in value if a.isalnum()]
        assert kept == (alnum[-4:] if len(alnum) > 4 else [])
