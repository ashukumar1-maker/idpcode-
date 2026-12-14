"""Checksum and structure validators. Pure functions: value text in, bool out, never raise, no clock, no randomness.

Sources (public rules, no library):
- Luhn mod 10, card length 13 to 19.
- ABA routing number: weights 3-7-1, sum divisible by 10 (not all zeros).
- IBAN: ISO 13616 / SWIFT registry lengths, mod 97 equals 1 (ISO 7064).
- SSN: SSA structure rules (area not 000, 666 or 900-999; group not 00; serial not 0000).
- ITIN: leading 9 and middle two digits 50-65, 70-88, 90-92 or 94-99 (IRS).
- EIN: two-digit prefix from the IRS list of valid campus prefixes.
The ITIN and EIN tables and the IBAN length table were written from the public rules without web access in this
run: they are marked UNVERIFIED in docs/decisions/DR-007 until the owner or a reviewer checks them against the sources.
"""
from __future__ import annotations

import re
from types import MappingProxyType

_ASCII_DIGITS = frozenset("0123456789")
MAX_VALUE_CHARS = 64          # longest value any rule can report; longer input is never valid


def _digits(text: str):
    """Digits of a value written with optional spaces or hyphens, or None for anything else."""
    if not isinstance(text, str) or len(text) > MAX_VALUE_CHARS:
        return None
    s = text.replace(" ", "").replace("-", "")
    return s if s and _ASCII_DIGITS.issuperset(s) else None


def luhn(text: str) -> bool:
    d = _digits(text)
    if d is None or not 13 <= len(d) <= 19:
        return False
    total = 0
    for i, ch in enumerate(reversed(d)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def aba(text: str) -> bool:
    d = _digits(text)
    if d is None or len(d) != 9 or d == "000000000":
        return False
    n = [int(c) for c in d]
    return (3 * (n[0] + n[3] + n[6]) + 7 * (n[1] + n[4] + n[7]) + (n[2] + n[5] + n[8])) % 10 == 0


IBAN_LENGTHS = MappingProxyType({
    "AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20, "BE": 16, "BG": 22, "BH": 22, "BR": 29, "BY": 28,
    "CH": 21, "CR": 22, "CY": 28, "CZ": 24, "DE": 22, "DK": 18, "DO": 28, "EE": 20, "EG": 29, "ES": 24, "FI": 18,
    "FO": 18, "FR": 27, "GB": 22, "GE": 22, "GI": 23, "GL": 18, "GR": 27, "GT": 28, "HR": 21, "HU": 28, "IE": 22,
    "IL": 23, "IQ": 23, "IS": 26, "IT": 27, "JO": 30, "KW": 30, "KZ": 20, "LB": 28, "LC": 32, "LI": 21, "LT": 20,
    "LU": 20, "LV": 21, "MC": 27, "MD": 24, "ME": 22, "MK": 19, "MR": 27, "MT": 31, "MU": 30, "NL": 18, "NO": 15,
    "PK": 24, "PL": 28, "PS": 29, "PT": 25, "QA": 29, "RO": 24, "RS": 22, "SA": 24, "SC": 31, "SE": 24, "SI": 19,
    "SK": 24, "SM": 27, "ST": 25, "SV": 28, "TL": 23, "TN": 24, "TR": 26, "UA": 29, "VA": 22, "VG": 24, "XK": 20,
})
_IBAN_CHARS = frozenset("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ")


def iban(text: str) -> bool:
    if not isinstance(text, str) or len(text) > MAX_VALUE_CHARS:
        return False
    s = text.replace(" ", "")
    if not _IBAN_CHARS.issuperset(s) or IBAN_LENGTHS.get(s[:2]) != len(s) or not s[2:4].isdigit():
        return False
    moved = s[4:] + s[:4]
    return int("".join(str(int(c, 36)) for c in moved)) % 97 == 1


_SSN = re.compile(r"(\d{3})-?(\d{2})-?(\d{4})", re.ASCII)
_EIN = re.compile(r"(\d{2})-?(\d{7})", re.ASCII)
_ITIN_GROUPS = frozenset(list(range(50, 66)) + list(range(70, 89)) + list(range(90, 93)) + list(range(94, 100)))
_EIN_PREFIXES = frozenset(
    [1, 2, 3, 4, 5, 6] + list(range(10, 17)) + list(range(20, 28)) + list(range(30, 40)) + list(range(40, 49))
    + list(range(50, 69)) + list(range(71, 78)) + list(range(80, 89)) + list(range(90, 96)) + [98, 99])


def ssn(text: str) -> bool:
    m = _SSN.fullmatch(text) if isinstance(text, str) and len(text) <= MAX_VALUE_CHARS else None
    if not m:
        return False
    area, group, serial = int(m[1]), int(m[2]), int(m[3])
    return area not in (0, 666) and area < 900 and group != 0 and serial != 0


def itin(text: str) -> bool:
    m = _SSN.fullmatch(text) if isinstance(text, str) and len(text) <= MAX_VALUE_CHARS else None
    return bool(m) and m[1][0] == "9" and int(m[2]) in _ITIN_GROUPS


def ein(text: str) -> bool:
    m = _EIN.fullmatch(text) if isinstance(text, str) and len(text) <= MAX_VALUE_CHARS else None
    return bool(m) and int(m[1]) in _EIN_PREFIXES


def ssn_tax_id(text: str) -> bool:
    if not isinstance(text, str) or len(text) > MAX_VALUE_CHARS:
        return False
    if re.fullmatch(r"\d{2}-\d{7}", text, re.ASCII):
        return ein(text)
    if re.fullmatch(r"\d{3}-\d{2}-\d{4}", text, re.ASCII):
        return ssn(text) or itin(text)
    if re.fullmatch(r"\d{9}", text, re.ASCII):    # bare 9 digits: any of the three structures
        return ssn(text) or itin(text) or ein(text[:2] + "-" + text[2:])
    return False


_NANP = re.compile(r"(?:\+?1[ .-]?)?\(?(\d{3})\)?[ .-]?(\d{3})[ .-]?(\d{4})", re.ASCII)


def nanp(text: str) -> bool:
    m = _NANP.fullmatch(text) if isinstance(text, str) and len(text) <= MAX_VALUE_CHARS else None
    if not m:
        return False
    return m[1][0] in "23456789" and m[2][0] in "23456789"


_MONTHS = MappingProxyType({"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
                            "oct": 10, "nov": 11, "dec": 12})
_MONTH_NAMES = frozenset(["jan", "january", "feb", "february", "mar", "march", "apr", "april", "may", "jun", "june",
                          "jul", "july", "aug", "august", "sep", "sept", "september", "oct", "october", "nov",
                          "november", "dec", "december"])
_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
_DOB_US = re.compile(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", re.ASCII)
_DOB_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})", re.ASCII)
_DOB_NAMED = re.compile(r"([A-Za-z]{3,9})\.? (\d{1,2}), (\d{4})", re.ASCII)


def _calendar_ok(year: int, month: int, day: int) -> bool:
    if not (1900 <= year <= 2099 and 1 <= month <= 12 and day >= 1):
        return False
    leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    return day <= _DAYS[month - 1] + (1 if month == 2 and leap else 0)


def dob(text: str) -> bool:
    """Calendar-valid date in 1900-2099. No 'today' comparison: the result never depends on the day it runs."""
    if not isinstance(text, str) or len(text) > MAX_VALUE_CHARS:
        return False
    if m := _DOB_US.fullmatch(text):
        return _calendar_ok(int(m[3]), int(m[1]), int(m[2]))
    if m := _DOB_ISO.fullmatch(text):
        return _calendar_ok(int(m[1]), int(m[2]), int(m[3]))
    if m := _DOB_NAMED.fullmatch(text):
        name = m[1].lower()
        return name in _MONTH_NAMES and _calendar_ok(int(m[3]), _MONTHS[name[:3]], int(m[2]))
    return False


VALIDATORS = MappingProxyType({"luhn": luhn, "aba": aba, "iban": iban, "ssn_tax_id": ssn_tax_id, "nanp": nanp,
                               "dob": dob})
