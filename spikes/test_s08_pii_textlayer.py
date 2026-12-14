import json
import pathlib

from s08_pii_textlayer import observe

OUT = pathlib.Path(__file__).parent / "out"


def test_s1_observations_are_recorded_and_match_dr004():
    obs = observe()
    OUT.mkdir(exist_ok=True)
    (OUT / "s08.json").write_text(json.dumps(obs, indent=1, sort_keys=True), encoding="utf-8")
    # separators: pdfium generates CR LF between lines, with zero-width boxes
    assert obs["generated_newline"] == {"count_equals_len": True, "separator": "\\r\\n", "separator_boxes_zero_size": True}
    assert obs["tstar_separator"] == "\\r\\n"
    # spaces have a near-zero-height box: "non-blank" must not rely on the box alone
    assert obs["space_box_height_pt"] < 0.05 and obs["letter_box_height_pt_size12"] > 5
    # a wide gap between two text objects is reported as a generated space
    assert obs["wide_gap_between_text_objects_inserts_space"] is True
    # non-BMP characters: pdfium counts UTF-16 units, Python counts code points -> index shift (handled inside the layer)
    sp = obs["special"]
    assert sp["non_bmp_shifts_index_by_one"] is True and sp["count"] == sp["len"] + 1
    assert sp["ligature_expands_to_two_chars_with_two_boxes"] is True and sp["soft_hyphen_kept"] is True
    assert sp["soft_hyphen_box_height_pt"] < 0.05 and all(h < 0.05 for h in sp["non_bmp_unit_boxes_height_pt"])
    assert obs["nbsp_kept_as_u00a0"] is True
