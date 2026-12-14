"""Wrapper for PII values. It is deliberately NOT a str subclass: json.dumps raises TypeError on it, so a value that
escapes the one serialiser fails closed instead of being written out. repr/str/format never show the value."""
from __future__ import annotations

_PLACEHOLDER = "<redacted>"


class Sensitive:
    __slots__ = ("_value",)

    def __init__(self, value: str):
        object.__setattr__(self, "_value", value)

    def __setattr__(self, name, value):
        raise AttributeError("immutable")

    def __getstate__(self):
        return self._value

    def __setstate__(self, state):
        object.__setattr__(self, "_value", state)

    def __repr__(self) -> str:
        return _PLACEHOLDER

    def __str__(self) -> str:
        return _PLACEHOLDER

    def __format__(self, spec: str) -> str:
        return _PLACEHOLDER

    def reveal(self) -> str:
        return self._value
