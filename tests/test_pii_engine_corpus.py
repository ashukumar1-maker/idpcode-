"""Engine-level accuracy on the synthetic corpus lines and the look-alike set (rules tuned against these; the numbers
are about synthetic text only and are no claim about real documents)."""
from barcode_detector.pii import engine
from barcode_detector.pii.registry import RULES
from pii_fakes import TEMPLATES, TYPES, make_fakes
from pii_lookalikes import LOOKALIKE_LINES

SEEDS = range(25)
LOOKALIKE_FALSE_MATCH_CEILING = 4       # first measured value (the 4 structurally valid HARD_LOOKALIKES); only lower it


def _found(line, rule_ids=None):
    rules = [r for r in RULES if rule_ids is None or r.id in rule_ids]
    return engine.scan_line(line, rules)


def test_engine_finds_every_expected_value_in_the_corpus_lines():
    misses = {}
    for seed in SEEDS:
        fakes = make_fakes(seed)
        for t in TYPES:
            line = TEMPLATES[t].format(v=fakes[t])
            hit = [c for c in _found(line, {t}) if c.pii_type == t and c.raw == fakes[t]]
            if not hit:
                misses.setdefault(t, []).append(seed)
    assert misses == {}, sorted(misses)


def test_all_types_together_still_report_each_expected_value():
    for seed in SEEDS:
        fakes = make_fakes(seed)
        for t in TYPES:
            line = TEMPLATES[t].format(v=fakes[t])
            assert any(c.pii_type == t and c.raw == fakes[t] for c in _found(line)), (t, seed)


def test_lookalike_lines_produce_no_more_false_matches_than_the_recorded_ceiling():
    false = [(c.pii_type, line) for line in LOOKALIKE_LINES for c in _found(line)]
    assert len(false) <= LOOKALIKE_FALSE_MATCH_CEILING, false
