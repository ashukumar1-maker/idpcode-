"""Pure candidate scanner (no pdfium, no logging). One text line in, candidates out.

Semantics (AD-22): lines are scanned one at a time; the line is folded length-preservingly so indices stay aligned
with the original characters; candidates need the keyword gate and the validator; confidence is
base + keyword_bonus*keyword + checksum_bonus*checksum, clamped to [0, 1], rounded to 2 decimals; candidates below
emit_floor are dropped; overlapping candidates of one type collapse; nothing is stored between calls.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType

from .registry import PREMASKED, PiiRule
from .validators import VALIDATORS

# NBSP -> space; Unicode dashes and the minus sign -> '-'; typographic apostrophes -> "'". All single BMP characters.
_FOLD = MappingProxyType({0x00A0: " ", 0x2007: " ", 0x202F: " ", 0x2018: "'", 0x2019: "'", 0x02BC: "'", 0x2212: "-",
                          0xFE58: "-", 0xFE63: "-", 0xFF0D: "-", **{cp: "-" for cp in range(0x2010, 0x2016)}})
_SLACK = 64   # the longest keyword is 32 characters; whitespace runs inside it may widen the slice


@dataclass(frozen=True)
class Candidate:
    pii_type: str
    start: int            # indices into the ORIGINAL line
    end: int
    confidence: float
    evidence: tuple[str, ...]
    raw: str = field(repr=False)


def fold(text: str) -> str:
    return text.translate(_FOLD)


def _has_keyword(rule: PiiRule, folded: str, start: int) -> bool:
    lo = max(0, start - rule.keyword_window - _SLACK)
    seg = folded[lo:start]
    for rx in rule.keyword_regexes:
        for m in rx.finditer(seg):
            if start - (lo + m.end()) <= rule.keyword_window:
                return True
    return False


def _sources(rule: PiiRule):
    """(pattern, needs_keyword, premasked) for every candidate shape of a rule."""
    yield rule.pattern, False, False
    if rule.keyword_pattern is not None:
        yield rule.keyword_pattern, True, False
    if rule.allow_premasked:
        yield PREMASKED, True, True


def _score(rule: PiiRule, keyword: bool, checksum: bool, premasked: bool) -> float:
    score = rule.base + rule.keyword_bonus * keyword + rule.checksum_bonus * checksum
    if premasked:
        score *= rule.premasked_factor
    return round(min(1.0, max(0.0, score)), 2)


def _scan_rule(rule: PiiRule, line: str, folded: str) -> list[Candidate]:
    out = []
    validate = VALIDATORS[rule.validator] if rule.validator else None
    for pattern, needs_keyword, premasked in _sources(rule):
        for m in pattern.finditer(folded):
            start, end = m.span(rule.value_group)
            keyword = _has_keyword(rule, folded, start)
            if (rule.keyword_required or needs_keyword) and not keyword:
                continue
            checksum = False
            if validate is not None and not premasked:
                if not validate(folded[start:end]):
                    continue
                checksum = True
            confidence = _score(rule, keyword, checksum, premasked)
            if confidence < rule.emit_floor:
                continue
            evidence = ("pattern",) + (("checksum",) if checksum else ()) + ((rule.keyword_evidence,) if keyword else ())
            out.append(Candidate(rule.id, start, end, confidence, evidence, line[start:end]))
    return out


def collapse(cands: list[Candidate]) -> list[Candidate]:
    """One type's overlapping candidates -> the best of each overlap: validator passed, keyword present, longer, earlier."""
    def key(c: Candidate):
        return ("checksum" not in c.evidence, not ({"keyword", "context"} & set(c.evidence)),
                -(c.end - c.start), c.start)

    kept: list[Candidate] = []
    for c in sorted(cands, key=key):
        if all(c.end <= k.start or c.start >= k.end for k in kept):
            kept.append(c)
    return sorted(kept, key=lambda c: (c.start, c.end))


def scan_line(line: str, rules) -> list[Candidate]:
    folded = fold(line)
    found: list[Candidate] = []
    for rule in rules:
        found += collapse(_scan_rule(rule, line, folded))
    return sorted(found, key=lambda c: (c.start, c.pii_type, c.end))
