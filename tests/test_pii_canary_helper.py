import pytest

import pii_canary as c


def test_helper_returns_true_when_any_rendering_is_present():
    assert c.leaks("xx 7391028465 yy", ["7391028465"]) and not c.leaks("clean text", ["7391028465"])
    assert c.leaks(b"..7391028465..", ["7391028465"])
    assert c.leaks("a" + "7391028465", ["zzz", "7391028465"])


def test_failure_message_is_fixed_and_never_contains_the_value():
    planted = "log line with 7391028465 inside"
    with pytest.raises(AssertionError) as e:
        c.assert_no_leak(planted, ["7391028465"])
    assert "7391028465" not in str(e.value) and "log line" not in str(e.value)
    c.assert_no_leak("clean", ["7391028465"])


def test_helper_checks_utf8_and_utf16_forms():
    assert c.leaks("7391028465".encode("utf-16-le"), ["7391028465"])
    assert c.leaks("7391028465".encode("utf-8"), ["7391028465"])
    assert not c.leaks("7391 0284 65", ["7391028465"])
