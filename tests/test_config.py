import pytest

from flexsetu.config import validate_mode


def test_offline_default():
    assert validate_mode({}) == "offline"


def test_credentials_do_not_enable_network_mode():
    assert validate_mode({"GEMINI_API_KEY": "synthetic-not-a-key"}) == "offline"


@pytest.mark.parametrize("mode", ["developer_free", "sponsored_enterprise", "paid", "", "typo"])
def test_other_modes_fail_closed(mode):
    with pytest.raises(RuntimeError, match="offline mode only"):
        validate_mode({"FLEXSETU_MODE": mode})
