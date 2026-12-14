"""ReDoS guard (AD-29): every rule scans adversarial lines of the cap length within a time bound, and no pattern has
an unbounded quantifier over a group that itself holds an unbounded quantifier."""
import re
import time

import pytest

from barcode_detector.config import Config
from barcode_detector.pii import engine
from barcode_detector.pii.registry import PREMASKED, RULES

CAP = Config().pii_max_line_chars
BOUND_S = 1.0


def _fill(unit: str, n: int = CAP) -> str:
    return (unit * (n // len(unit) + 1))[:n]


INPUTS = {
    "digit_run": _fill("1"),
    "digit_sep_hyphen": _fill("1-"),
    "digit_sep_space": _fill("1 "),
    "digit_groups": _fill("1234 "),
    "letter_run_then_at": "a" * (CAP - 1) + "@",
    "dotted_local_then_at": _fill("a.") [:CAP - 1] + "@",
    "at_chain": _fill("a@"),
    "hyphens": _fill("-"),
    "spaces": _fill(" "),
    "hyphen_space": _fill("- "),
    "near_miss_keywords": _fill("account numbe "),
    "keyword_glued": _fill("acct"),
    "keyword_then_digits": _fill("Account 1") ,
    "alnum_run": _fill("A1"),
    "upper_run": _fill("A"),
    "capitalised_words": _fill("Aa "),
    "street_like": _fill("12 Main "),
    "phone_like": _fill("(212) "),
    "date_like": _fill("12/12/"),
    "month_like": _fill("Jan 1, "),
    "iban_like": _fill("GB82 "),
    "premasked_like": _fill("XXXX "),
    "star_run": _fill("*"),
    "unicode_dashes": _fill("1\u20131 "),
    "name_labels": _fill("Name: Aa "),
}


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.id)
@pytest.mark.parametrize("name", sorted(INPUTS))
def test_every_rule_scans_adversarial_lines_of_cap_length_within_1_second(rule, name):
    line = INPUTS[name]
    assert len(line) == CAP
    t0 = time.perf_counter()
    engine.scan_line(line, [rule])
    assert time.perf_counter() - t0 < BOUND_S


def test_all_rules_together_on_every_adversarial_line_within_a_few_seconds():
    for name, line in INPUTS.items():
        t0 = time.perf_counter()
        engine.scan_line(line, list(RULES))
        assert time.perf_counter() - t0 < 4 * BOUND_S, name


def _groups(source: str):
    """Yield (body, quantifier text after the group) for every parenthesised group, ignoring escapes and classes."""
    stack, i, in_class = [], 0, False
    while i < len(source):
        ch = source[i]
        if ch == "\\":
            i += 2
            continue
        if in_class:
            in_class = ch != "]"
        elif ch == "[":
            in_class = True
        elif ch == "(":
            stack.append(i)
        elif ch == ")" and stack:
            start = stack.pop()
            m = re.match(r"[+*?]|\{\d+(?:,\d*)?\}", source[i + 1:])
            yield source[start + 1:i], (m.group(0) if m else "")
        i += 1


def _unbounded(text: str) -> bool:
    text = re.sub(r"\\.", "", text)
    text = re.sub(r"\[(?:\\.|[^\]])*\]", "C", text)
    return bool(re.search(r"[+*]|\{\d+,\}", text))


def test_no_nested_quantifier_shapes_in_patterns():
    sources = [r.pattern.pattern for r in RULES] + [r.keyword_pattern.pattern for r in RULES if r.keyword_pattern]
    sources.append(PREMASKED.pattern)
    for src in sources:
        for body, quant in _groups(src):
            if body.startswith(("?<", "?=", "?!")):
                continue
            unbounded_outer = quant[:1] in ("+", "*") or bool(re.fullmatch(r"\{\d+,\}", quant))
            assert not (unbounded_outer and _unbounded(body)), (src, body, quant)


def test_the_heuristic_flags_a_classic_catastrophic_pattern():
    assert any(_unbounded(body) and q in ("+", "*") for body, q in _groups(r"(a+)+$"))
    assert not any(_unbounded(body) and q in ("+", "*") for body, q in _groups(r"(?: ?[A-Z0-9]){11,30}"))


def test_keyword_regexes_are_also_linear_on_adversarial_input():
    for rule in RULES:
        for rx in rule.keyword_regexes:
            for line in (INPUTS["near_miss_keywords"], INPUTS["spaces"], INPUTS["keyword_glued"]):
                t0 = time.perf_counter()
                list(rx.finditer(line))
                assert time.perf_counter() - t0 < BOUND_S
