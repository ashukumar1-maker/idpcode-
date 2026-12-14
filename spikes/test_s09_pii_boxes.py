import json
import pathlib

from s09_pii_boxes import measure, pdfium_union

OUT = pathlib.Path(__file__).parent / "out"


def test_s2_descender_aware_convention_reaches_iou_085_and_cap_only_does_not():
    m = measure()
    OUT.mkdir(exist_ok=True)
    (OUT / "s09.json").write_text(json.dumps(m, indent=1, sort_keys=True), encoding="utf-8")
    assert m["min_iou_descender_aware"] >= 0.85
    assert m["min_iou_cap_only"] < 0.85          # cap-height-only boxes are not enough for values with descenders


def test_s2_pdfium_boxes_are_ink_boxes_scaled_with_size():
    for size in (8, 10, 12, 18):
        x0, y0, x1, y1 = pdfium_union("12345", size)
        assert abs((y1 - y0) / size - 0.72) < 0.02          # digit height ~ cap height, not ascent+descent
        assert y0 >= 200.0 - 0.02 * size                      # digits do not extend below the baseline
