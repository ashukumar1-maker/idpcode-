import pathlib, pytest
from dr_check import check_record

DEC = pathlib.Path(__file__).resolve().parents[1] / "docs" / "decisions"
REQUIRED: list[str] = ["DR-001", "DR-002", "DR-003", "DR-004", "DR-005", "DR-006"]          # each spike task appends its id (DR-001 ...)
GOOD = "\n".join(["## Question", "q", "## Method", "m", "## Result", "r", "## Decision", "d",
                  "## Affects", "AD-4", "## Status", "Status: proposed"])

def test_good_record_has_no_problems():
    assert check_record(GOOD) == []

@pytest.mark.parametrize("bad,needle", [
    (GOOD.replace("## Result", "## Results"), "## Result"),
    (GOOD + "\nTBD", "TBD"),
    (GOOD.replace("Status: proposed", ""), "Status:"),
])
def test_bad_records_are_reported(bad, needle):
    assert any(needle in p for p in check_record(bad))

@pytest.mark.parametrize("dr", REQUIRED)
def test_required_record_complete(dr):
    files = list(DEC.glob(f"{dr}-*.md"))
    assert len(files) == 1, f"{dr} missing"
    assert check_record(files[0].read_text(encoding="utf-8")) == []
