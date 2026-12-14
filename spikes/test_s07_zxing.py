import json, pathlib
import numpy as np, zxingcpp
from s07_zxing import make_qr, observe

OUT = pathlib.Path(__file__).parent / "out"

def test_api_surface_is_observed():
    obs = observe()
    OUT.mkdir(exist_ok=True)
    (OUT / "s07.json").write_text(json.dumps(obs, indent=2), encoding="utf-8")
    assert obs["read_barcodes_params"] and obs["result_attrs"]

def test_clean_qr_decodes_with_four_corner_position():
    img = make_qr("SPIKE-QR-0001")
    (res,) = zxingcpp.read_barcodes(img)
    assert res.text == "SPIKE-QR-0001"
    p = res.position
    assert all(hasattr(getattr(p, c), "x") for c in ("top_left", "top_right", "bottom_right", "bottom_left"))

def test_return_errors_on_damaged_qr_is_characterised():
    img = make_qr("SPIKE-QR-0002")
    img[: img.shape[0] // 2, : img.shape[1] // 2] = 255            # erase one quarter incl. a finder pattern
    res = zxingcpp.read_barcodes(img, return_errors=True)
    # The recorded answer (observe()["damaged_has_position"]) decides AD-4; this only pins that the call works.
    assert isinstance(res, list)
