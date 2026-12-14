"""Rule registry: the 14 closed PII type ids, as frozen data records compiled once at import.

A rule is data only (pattern, keywords, validator name, confidence constants). Rules are never loaded from disk,
settings or the request. Adding a type or locale is a new entry; it never changes the meaning of an existing id.
Changing any rule requires a new RULESET_VERSION (the fingerprint test enforces it).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

from .validators import VALIDATORS

RULESET_VERSION = "r1"

_ID = re.compile(r"[a-z][a-z0-9_]*")
_LOCALES = ("US", "INTL")
_RECALL = ("higher", "medium", "lower")
_CONTEXT = ("same_line", "same_or_previous_line")
_EVIDENCE = ("keyword", "context")


def compile_pattern(body: str, numeric: bool = False) -> re.Pattern:
    """Candidate pattern: the value is group 'v', never glued to a letter or digit; numeric rules also refuse a
    decimal or thousands continuation (1234567.89, 1,234,567)."""
    lead = r"(?<![A-Za-z0-9])" + (r"(?<!\d[.,])" if numeric else "")
    tail = r"(?![A-Za-z0-9])" + (r"(?![.,]\d)" if numeric else "")
    return re.compile(lead + "(?P<v>" + body + ")" + tail, re.ASCII)


def _keyword_regex(words: tuple[str, ...], flags: int):
    if not words:
        return None
    alt = "|".join(r"\s+".join(re.escape(p) for p in w.split()) for w in words)
    return re.compile(r"(?<![A-Za-z0-9])(?:" + alt + r")(?![A-Za-z0-9])", re.ASCII | flags)


@dataclass(frozen=True)
class PiiRule:
    id: str
    label: str
    locale: str
    recall: str
    pattern: re.Pattern
    value_group: str = "v"
    keywords: tuple[str, ...] = ()
    cased_keywords: tuple[str, ...] = ()            # matched case-sensitively (US state abbreviations)
    keyword_window: int = 40                        # characters allowed between the keyword's end and the value
    keyword_required: bool = False
    context: str = "same_line"
    validator: str | None = None
    base: float = 0.40
    keyword_bonus: float = 0.25
    checksum_bonus: float = 0.30
    premasked_factor: float = 0.8
    emit_floor: float = 0.5
    allow_premasked: bool = False
    keyword_pattern: re.Pattern | None = None       # extra shape that is a candidate only with a keyword
    keyword_evidence: str = "keyword"               # evidence label a keyword hit earns ("context" for ZIP)
    keyword_regexes: tuple = field(init=False, repr=False, compare=False, default=())

    def __post_init__(self):
        if not _ID.fullmatch(self.id):
            raise ValueError("invalid rule id")
        if self.locale not in _LOCALES or self.recall not in _RECALL or self.context not in _CONTEXT:
            raise ValueError("invalid rule enum")
        if self.keyword_evidence not in _EVIDENCE:
            raise ValueError("invalid keyword evidence")
        if self.validator is not None and self.validator not in VALIDATORS:
            raise ValueError("unknown validator")
        if self.keyword_window < 1 or any(len(k) > 32 for k in self.keywords + self.cased_keywords):
            raise ValueError("invalid keyword settings")
        for v in (self.base, self.keyword_bonus, self.checksum_bonus, self.emit_floor):
            if not 0.0 <= v <= 1.0:
                raise ValueError("score out of range")
        if not 0.0 < self.premasked_factor <= 1.0:
            raise ValueError("invalid premasked factor")
        regexes = (_keyword_regex(self.keywords, re.IGNORECASE), _keyword_regex(self.cased_keywords, 0))
        object.__setattr__(self, "keyword_regexes", tuple(r for r in regexes if r is not None))

    @property
    def requires_keyword(self) -> bool:
        return self.keyword_required


def fingerprint(rules) -> str:
    """Hash of every rule field that can change output. Compiled objects are represented by source and flags."""
    rows = []
    for r in rules:
        rows.append([r.id, r.label, r.locale, r.recall, r.pattern.pattern, r.pattern.flags, r.value_group,
                     list(r.keywords), list(r.cased_keywords), r.keyword_window, r.keyword_required, r.context,
                     r.validator, r.base, r.keyword_bonus, r.checksum_bonus, r.premasked_factor, r.emit_floor,
                     r.allow_premasked, r.keyword_pattern.pattern if r.keyword_pattern else None,
                     r.keyword_evidence])
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode("utf-8")).hexdigest()


# Pre-masked value written by the document itself (XXXX1234, ***-**-1234, **** **** **** 1234).
PREMASKED = compile_pattern(r"[Xx*\u2022]{2,16}(?:[ -][Xx*\u2022]{2,16}){0,3}[ -]?\d{4}")

_STATES = ("AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY",
           "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH",
           "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY")
_SUFFIX = ("St|Street|Ave|Avenue|Rd|Road|Blvd|Boulevard|Dr|Drive|Ln|Lane|Ct|Court|Way|Pl|Place|Pkwy|Parkway|Hwy|"
           "Highway")
_MONTH = ("Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|"
          "Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?")
_LABELS = "Name|Customer|Borrower|Co-Borrower|Account|Holder|Cardholder|Card|On"

RULES: tuple[PiiRule, ...] = (
    PiiRule("account_number", "Account number", "US", "higher",
            compile_pattern(r"\d(?:[ -]?\d){5,16}", numeric=True),
            keywords=("account", "acct", "a/c"), keyword_required=True, checksum_bonus=0.0, allow_premasked=True),
    PiiRule("bank_loan_number", "Bank, loan or reference number", "US", "higher",
            compile_pattern(r"(?=[A-Za-z]{0,19}\d)[A-Za-z0-9]{6,20}", numeric=True),
            keywords=("loan", "reference", "ref"), keyword_required=True, checksum_bonus=0.0),
    PiiRule("ssn_tax_id", "SSN or tax ID (EIN, ITIN)", "US", "higher",
            compile_pattern(r"\d{3}-\d{2}-\d{4}|\d{2}-\d{7}", numeric=True),
            keywords=("ssn", "social security", "tin", "ein", "itin", "tax id", "taxpayer"),
            validator="ssn_tax_id", allow_premasked=True,
            keyword_pattern=compile_pattern(r"\d{9}", numeric=True)),
    PiiRule("payment_card", "Payment card number", "US", "higher",
            compile_pattern(r"\d{4}(?:[ -]?\d{4}){3}|\d{4}[ -]\d{6}[ -]\d{5}|\d{13,19}", numeric=True),
            keywords=("card", "visa", "mastercard", "amex", "american express", "discover", "credit", "debit"),
            validator="luhn"),
    PiiRule("routing_number", "Bank routing number (ABA)", "US", "higher",
            compile_pattern(r"\d{9}", numeric=True),
            keywords=("routing", "aba", "rtn"), validator="aba"),
    PiiRule("iban", "IBAN", "INTL", "higher",
            compile_pattern(r"[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}"),
            keywords=("iban",), validator="iban"),
    PiiRule("phone", "Phone number", "US", "medium",
            compile_pattern(r"(?:\+?1[ .-])?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}", numeric=True),
            keywords=("phone", "tel", "telephone", "mobile", "cell", "fax"), validator="nanp",
            keyword_pattern=compile_pattern(r"\d{10}", numeric=True)),
    PiiRule("email", "Email address", "US", "higher",
            compile_pattern(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){0,5}\.[A-Za-z]{2,24}"),
            keywords=("email", "e-mail"), base=0.85, keyword_bonus=0.10, checksum_bonus=0.0),
    PiiRule("date_of_birth", "Date of birth", "US", "medium",
            compile_pattern(r"\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}-\d{2}-\d{2}|(?i:" + _MONTH + r")\.? \d{1,2}, \d{4}",
                            numeric=True),
            keywords=("dob", "date of birth", "birth date", "birthdate", "born"), keyword_window=30,
            keyword_required=True, validator="dob"),
    PiiRule("drivers_license", "Driver's licence number", "US", "medium",
            compile_pattern(r"(?=[A-Za-z]{0,14}\d)[A-Za-z0-9]{5,15}", numeric=True),
            keywords=("driver's license", "driver's licence", "drivers license", "driver license", "dl no", "dln"),
            keyword_window=25, keyword_required=True, checksum_bonus=0.0),
    PiiRule("passport", "Passport number", "US", "medium",
            compile_pattern(r"(?=[A-Za-z]{0,8}\d)[A-Za-z0-9]{6,9}", numeric=True),
            keywords=("passport",), keyword_window=25, keyword_required=True, checksum_bonus=0.0),
    PiiRule("postal_code", "ZIP or postal code", "US", "medium",
            compile_pattern(r"\d{5}(?:-\d{4})?", numeric=True),
            keywords=("zip", "zip code", "postal", "postal code"), cased_keywords=_STATES, keyword_window=8,
            checksum_bonus=0.0, keyword_evidence="context"),
    PiiRule("street_address", "Street address", "US", "lower",
            compile_pattern(r"\d{1,6}(?: (?:[A-Z][A-Za-z.'-]*|\d{1,3}(?:st|nd|rd|th))){1,4} (?i:" + _SUFFIX + r")\.?"
                            r"(?:,? (?:(?i:apt|suite|ste|unit)\.? ?#?|#)[A-Za-z0-9-]{1,6})?"),
            base=0.55, keyword_bonus=0.0, checksum_bonus=0.0),
    PiiRule("person_name", "Person name (labelled)", "US", "lower",
            compile_pattern(r"(?!(?:" + _LABELS + r")\b)[A-Z][a-z'-]+(?: (?:[A-Z][a-z'-]+|[A-Z]\.)){1,3}"),
            keywords=("name", "customer name", "borrower", "co-borrower", "account holder", "cardholder",
                      "card holder", "name on card"), keyword_window=3, keyword_required=True, checksum_bonus=0.0),
)
