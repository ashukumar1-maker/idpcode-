"""Per-request PII options from the query string: pii=<ids|all> and pii_raw=<true|false>.

Pure and strict: every bad shape is an error with a stable code and a fixed message; the offending value is never
echoed. Other parameters (for example the platform's own `code`) are ignored without being read further.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType

from .registry import RULES

MAX_VALUE_CHARS = 512

_MESSAGES = MappingProxyType({
    "invalid_pii_type": "An unknown PII type was requested. See GET /api/pii-types for the available types.",
    "invalid_pii_option": "The pii or pii_raw option is malformed.",
    "pii_raw_requires_type": "pii_raw=true needs at least one PII type in the pii option.",
})


class PiiRequestError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code
        self.message = _MESSAGES[code]


@dataclass(frozen=True)
class PiiRequest:
    types: tuple[str, ...] = ()
    raw: bool = False

    @property
    def active(self) -> bool:
        return bool(self.types)

    def to_dict(self) -> dict:
        return {"types": list(self.types), "raw": self.raw}

    @classmethod
    def from_dict(cls, data) -> "PiiRequest":
        if not data:
            return cls.OFF
        return cls(tuple(data["types"]), bool(data["raw"]))


PiiRequest.OFF = PiiRequest()


def _single(values, name: str):
    """The one value of a parameter, or None when absent. Repeats, empty lists and over-long values are errors."""
    if name not in values:
        return None
    got = values[name]
    if len(got) != 1 or not isinstance(got[0], str) or len(got[0]) > MAX_VALUE_CHARS:
        raise PiiRequestError("invalid_pii_option")
    return got[0]


def parse(query) -> PiiRequest:
    values = query or {}
    pii = _single(values, "pii")
    raw = _single(values, "pii_raw")
    tokens: list[str] = []
    if pii is not None:
        tokens = [t.strip() for t in pii.split(",")]
        if not pii.strip() or any(not t for t in tokens) or ("all" in tokens and len(tokens) > 1):
            raise PiiRequestError("invalid_pii_option")
    raw_flag = False
    if raw is not None:
        if raw not in ("true", "false"):
            raise PiiRequestError("invalid_pii_option")
        raw_flag = raw == "true"
    ids = {r.id for r in RULES}
    if tokens == ["all"]:
        types = tuple(sorted(ids))
    else:
        if any(t not in ids for t in tokens):
            raise PiiRequestError("invalid_pii_type")
        types = tuple(sorted(set(tokens)))
    if raw_flag and not types:
        raise PiiRequestError("pii_raw_requires_type")
    return PiiRequest(types, raw_flag) if types else PiiRequest.OFF
