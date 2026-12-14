import json
import pathlib

from s11_pii_hidden_text import observe

OUT = pathlib.Path(__file__).parent / "out"


def test_s7_hidden_text_is_in_the_layer_and_the_gate_counts_all_characters():
    o = observe()
    OUT.mkdir(exist_ok=True)
    (OUT / "s11.json").write_text(json.dumps(o, indent=1, sort_keys=True), encoding="utf-8")
    # OD-7: invisible (Tr 3) and white-fill text is counted and returned
    assert o["invisible_render_mode_3"]["text"] == "ACCT 12345 HIDDEN"
    assert o["white_fill"]["text"] == "ACCT 12345 HIDDEN"
    assert o["image_plus_invisible_text"]["count"] == 17
    # image-only and blank pages have no characters
    assert o["image_only"]["count"] == 0 and o["blank_page"]["count"] == 0
    # the gate is on pdfium's character count (whitespace and the generated CR LF included), not on non-space characters
    assert o["nineteen_chars_one_line"]["count"] == 19 and o["twenty_chars_one_line"]["count"] == 20
    assert o["nineteen_non_space_in_twenty_chars"]["count"] == 20
    assert o["two_short_lines_9_plus_8"]["count"] == 19          # 9 + 2 (CR LF) + 8
    assert o["spaces_only_20"]["count"] < 20                      # runs of spaces are not a way to pass the gate
