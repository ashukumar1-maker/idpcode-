import json
import pathlib

import pypdfium2 as pdfium
import pytest

from barcode_detector.geometry import Frame, user_to_frame
from s10_pdf_variants import expected_frame_point, expected_frame_size, mini_pdf, text_op

OUT = pathlib.Path(__file__).parent / "out"
MEDIA = (300, 400)
FULL = (0, 0, 300, 400)
CROP = (20, 30, 260, 380)
CASES = [(r, c) for r in (0, 90, 180, 270) for c in (FULL, CROP)]
_ROWS: list[dict] = []


def _page(rotate, crop):
    pdf = pdfium.PdfDocument(mini_pdf(text_op(60, 250, 12, "12345"), media=MEDIA, rotate=rotate,
                                      crop=None if crop == FULL else crop))
    return pdf[0]


@pytest.mark.parametrize("rotate,crop", CASES)
def test_s3_charbox_is_unrotated_user_space_and_user_to_frame_matches_analytic_corners(rotate, crop):
    page = _page(rotate, crop)
    w, h = page.get_size()
    assert (round(w, 2), round(h, 2)) == tuple(round(v, 2) for v in expected_frame_size(rotate, crop))
    frame = Frame(width_pt=float(w), height_pt=float(h), raster_w=int(w * 4), raster_h=int(h * 4))
    tp = page.get_textpage()
    l, b, r, t = tp.get_charbox(0)
    base = _page(0, FULL).get_textpage().get_charbox(0)
    assert [round(v, 2) for v in (l, b, r, t)] == [round(v, 2) for v in base]     # unrotated, crop-independent
    worst = 0.0
    for (ux, uy) in ((l, b), (r, b), (r, t), (l, t)):
        got = user_to_frame(page, frame, ux, uy)
        exp = expected_frame_point(ux, uy, rotate, crop)
        worst = max(worst, abs(got[0] - exp[0]), abs(got[1] - exp[1]))
    _ROWS.append({"rotate": rotate, "crop": list(crop), "frame_pt": [round(w, 2), round(h, 2)], "max_corner_error_pt": round(worst, 3)})
    assert worst <= 0.15


def test_s3_record_table():
    OUT.mkdir(exist_ok=True)
    (OUT / "s10.json").write_text(json.dumps(sorted(_ROWS, key=lambda r: (r["rotate"], r["crop"])), indent=1), encoding="utf-8")
    assert len(_ROWS) == len(CASES)
