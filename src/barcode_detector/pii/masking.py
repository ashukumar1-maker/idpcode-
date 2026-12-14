"""Masking: keep the last 4 alphanumeric characters, star every earlier one, keep separators and length.

"Alphanumeric" is str.isalnum, so accented letters count like ASCII ones. Values with 4 or fewer alphanumerics are
fully masked. The rule is uniform for every PII type.
"""
from __future__ import annotations

KEEP = 4


def mask(text: str) -> str:
    total = sum(c.isalnum() for c in text)
    stars = total if total <= KEEP else total - KEEP    # alphanumerics with an index below this are starred
    seen = 0
    out = []
    for c in text:
        if c.isalnum():
            out.append("*" if seen < stars else c)
            seen += 1
        else:
            out.append(c)
    return "".join(out)
