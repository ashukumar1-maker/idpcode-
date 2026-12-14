"""Seeded fake PII values for synthetic documents. Nothing here belongs to a real person, card, bank or account.

Cards use the public 411111 test prefix; routing and IBAN values are computed from made-up bases; phones use the
fictional 555-01XX exchange range; emails use example.test; names come from a fixed synthetic list. Structurally valid
SSN-like values can coincide with a real one by chance; they are never labelled or treated as real.
"""
from __future__ import annotations

import random

TYPES = ["account_number", "bank_loan_number", "ssn_tax_id", "payment_card", "routing_number", "iban", "phone",
         "email", "date_of_birth", "drivers_license", "passport", "postal_code", "street_address", "person_name"]

NAMES = ["John Smith", "Mary Ann Jones", "Alex Doe", "Priya Raman", "Lucas Meyer", "Sofia Alvarez"]
STREETS = ["Main", "Oak", "Maple", "Cedar", "Elm", "Willow"]
_EIN_PREFIXES = [12, 20, 31, 45, 52, 61, 74, 83, 91, 98]


def luhn_complete(prefix: str) -> str:
    total = 0
    for i, ch in enumerate(reversed(prefix)):
        d = int(ch) * (2 if i % 2 == 0 else 1)
        total += d - 9 if d > 9 else d
    return prefix + str((10 - total % 10) % 10)


def aba_complete(first8: str) -> str:
    d = [int(c) for c in first8]
    total = 3 * (d[0] + d[3] + d[6]) + 7 * (d[1] + d[4] + d[7]) + (d[2] + d[5])
    return first8 + str((10 - total % 10) % 10)


def iban_complete(country: str, bban: str) -> str:
    digits = "".join(str(int(c, 36)) for c in bban + country + "00")
    return f"{country}{98 - int(digits) % 97:02d}{bban}"


def make_fakes(seed: int = 0) -> dict[str, str]:
    r = random.Random(seed)
    digits = lambda n: "".join(str(r.randrange(10)) for _ in range(n))
    card = luhn_complete("411111" + digits(9))
    iban = iban_complete("GB", "WEST" + digits(14))
    month, day, year = r.randint(1, 12), r.randint(1, 28), r.randint(1950, 2002)
    return {
        "account_number": str(r.randint(1, 9)) + digits(9),
        "bank_loan_number": "LN" + digits(8),
        "ssn_tax_id": f"{r.randint(100, 665):03d}-{r.randint(10, 99):02d}-{r.randint(1000, 9999):04d}",
        "payment_card": " ".join(card[i:i + 4] for i in range(0, 16, 4)),
        "routing_number": aba_complete(str(r.randint(1, 9)) + digits(7)),
        "iban": " ".join(iban[i:i + 4] for i in range(0, len(iban), 4)),
        "phone": f"({r.randint(2, 9)}{digits(2)}) 555-01{digits(2)}",
        "email": f"user{digits(4)}@example.test",
        "date_of_birth": f"{month:02d}/{day:02d}/{year}",
        "drivers_license": "D" + digits(7),
        "passport": "P" + digits(8),
        "postal_code": str(r.randint(2, 9)) + digits(4),
        "street_address": f"{r.randint(10, 9999)} {r.choice(STREETS)} Street",
        "person_name": r.choice(NAMES),
    }


# Line template per type. The value is the only part a match must cover.
TEMPLATES = {
    "account_number": "Account Number: {v}",
    "bank_loan_number": "Loan No: {v}",
    "ssn_tax_id": "SSN: {v}",
    "payment_card": "Card number: {v}",
    "routing_number": "Routing number: {v}",
    "iban": "IBAN: {v}",
    "phone": "Phone: {v}",
    "email": "Email: {v}",
    "date_of_birth": "DOB: {v}",
    "drivers_license": "DL No: {v}",
    "passport": "Passport No: {v}",
    "postal_code": "Oakland, CA {v}",
    "street_address": "Mail to {v} today",
    "person_name": "Customer Name: {v}",
}
