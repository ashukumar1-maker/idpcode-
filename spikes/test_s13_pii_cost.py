import json
import pathlib

from s13_pii_cost import measure

OUT = pathlib.Path(__file__).parent / "out"


def test_s13_text_extraction_is_much_cheaper_than_other_lines_and_scales_to_the_cap():
    rows = measure()
    OUT.mkdir(exist_ok=True)
    (OUT / "s13.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    biggest = rows[-1]
    assert biggest["count"] >= 190_000 and biggest["count"] == biggest["text_len"]
    # one count + one read is far cheaper than the per-character other-lines loop on the same page
    assert biggest["count_chars_s"] + biggest["get_text_range_s"] < biggest["find_other_lines_s"]
    assert biggest["charbox_x100_s"] < 1.0
