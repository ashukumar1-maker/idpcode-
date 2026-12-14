import pathlib
from s04_audit import audit_ids

DR = pathlib.Path(__file__).resolve().parents[1] / "docs" / "decisions"

def test_every_reported_vulnerability_is_dispositioned():
    ids = audit_ids()
    files = list(DR.glob("DR-002-*.md"))
    assert files, "DR-002 not written"
    text = files[0].read_text(encoding="utf-8")
    assert all(i in text for i in ids), [i for i in ids if i not in text]
    if not ids:
        assert "no vulnerabilities reported" in text.lower()
