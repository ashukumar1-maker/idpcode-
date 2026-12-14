import json
import pickle

import pytest

from barcode_detector.sensitive import Sensitive

SECRET = "fake-secret-value-0042"


def _leaks(text) -> bool:   # boolean helper: a failing assertion cannot print the value
    return SECRET in text


def test_is_not_a_str_subclass():
    assert not isinstance(Sensitive(SECRET), str)
    assert not issubclass(Sensitive, str)


def test_repr_str_format_and_fstring_are_a_fixed_placeholder():
    s = Sensitive(SECRET)
    rendered = [repr(s), str(s), format(s), f"{s}", f"{s!r}", "%s" % s, "%r" % s, repr([s]), repr({"v": s})]
    assert not any(_leaks(r) for r in rendered)
    assert repr(s) == str(s) == format(s) == "<redacted>"


def test_json_dumps_raises_type_error():
    with pytest.raises(TypeError):
        json.dumps({"v": Sensitive(SECRET)})


def test_pickle_roundtrip_keeps_value_for_reveal():
    back = pickle.loads(pickle.dumps(Sensitive(SECRET)))
    assert isinstance(back, Sensitive) and back.reveal() == SECRET


def test_reveal_returns_the_original():
    assert Sensitive(SECRET).reveal() == SECRET


def test_has_no_instance_dict_and_does_not_look_like_a_masked_value():
    s = Sensitive(SECRET)
    assert not hasattr(s, "__dict__")
    assert "*" not in repr(s)
