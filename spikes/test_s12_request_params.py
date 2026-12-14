import json
import pathlib

from s12_request_params import observe

OUT = pathlib.Path(__file__).parent / "out"


def test_s5_url_query_keeps_repeats_and_blanks_and_the_code_parameter():
    o = observe()
    OUT.mkdir(exist_ok=True)
    (OUT / "s12.json").write_text(json.dumps(o, indent=1, sort_keys=True), encoding="utf-8")
    assert o["url_keeps_full_query"] is True
    assert o["parse_qs_pii"] == ["a,b", "c"]               # repeats visible (needed for invalid_pii_option)
    assert o["parse_qs_keeps_blank_pii_raw"] is True        # blank values visible
    assert o["code_present_in_url"] is True                 # `code` is in the URL and must be ignored by the parser
    assert o["params_collapses_repeats"] is True            # req.params holds one value per name: not usable for validation
    assert o["empty_query_url_gives_empty_map"] is True
