import re
from dataclasses import asdict, fields
from pathlib import Path

from barcode_detector.config import Config

ALLOWED = {"enable_pii", "pii_max_page_chars", "pii_max_line_chars", "pii_max_matches_per_page"}
SRC = Path(__file__).resolve().parent.parent / "src"


def test_defaults():
    c = Config()
    assert (c.enable_pii, c.pii_max_page_chars, c.pii_max_line_chars, c.pii_max_matches_per_page) == \
        (False, 200_000, 2_000, 500)


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    monkeypatch.setenv("BD_PII_MAX_PAGE_CHARS", "10")
    monkeypatch.setenv("BD_PII_MAX_LINE_CHARS", "20")
    monkeypatch.setenv("BD_PII_MAX_MATCHES_PER_PAGE", "30")
    c = Config.from_env()
    assert c.enable_pii is True and (c.pii_max_page_chars, c.pii_max_line_chars, c.pii_max_matches_per_page) == (10, 20, 30)
    monkeypatch.setenv("BD_ENABLE_PII", "0")
    assert Config.from_env().enable_pii is False


def test_config_has_no_pii_type_selector():
    pii_fields = {f.name for f in fields(Config) if "pii" in f.name}
    assert pii_fields == ALLOWED
    names = set()
    for path in SRC.rglob("*.py"):
        names |= set(re.findall(r"BD_(?:ENABLE_PII|PII\w*)", path.read_text(encoding="utf-8")))
    assert names <= {"BD_" + n.upper() for n in ALLOWED}


def test_config_roundtrips_through_asdict_for_the_worker():
    c = Config(enable_pii=True, pii_max_page_chars=5)
    d = asdict(c)
    assert Config(**{**d, "other_font_patterns": tuple(d["other_font_patterns"])}) == c
