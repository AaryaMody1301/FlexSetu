import pytest

from flexsetu.config import validate_database_url, validate_mode
from flexsetu.database import Database


def test_offline_default():
    assert validate_mode({}) == "offline"


def test_credentials_do_not_enable_network_mode():
    assert validate_mode({"GEMINI_API_KEY": "synthetic-not-a-key"}) == "offline"


@pytest.mark.parametrize("mode", ["developer_free", "sponsored_enterprise", "paid", "", "typo"])
def test_other_modes_fail_closed(mode):
    with pytest.raises(RuntimeError, match="offline mode only"):
        validate_mode({"FLEXSETU_MODE": mode})


@pytest.mark.parametrize("url", [
    "postgresql://localhost/flexsetu", "postgresql://user@127.0.0.1:5432/flexsetu",
    "postgresql://user:synthetic-password@[::1]:55432/flexsetu_test",
])
def test_loopback_database_urls(url):
    assert validate_database_url(url) == url


@pytest.mark.parametrize("url", [
    "postgresql://example.org/db", "host=localhost dbname=flexsetu",
    "postgresql:///flexsetu", "postgresql://localhost/",
    "postgresql://localhost/db?host=example.org", "postgresql://localhost/db?service=other",
    "postgresql://localhost:0/db", "postgresql://localhost/db#fragment",
    "postgresql://user:synthetic-secret@example.org/db", "postgresql://localhost:xyz/db",
])
def test_bad_database_configuration_is_rejected_without_echo(url):
    with pytest.raises(ValueError) as exc:
        Database(url)
    assert url not in str(exc.value)
    assert "synthetic-secret" not in str(exc.value)


def test_schema_configuration_cannot_inject_sql():
    with pytest.raises(ValueError):
        Database("postgresql://localhost/flexsetu", schema="public; DROP SCHEMA public")


def test_database_representation_hides_url():
    assert "synthetic-secret" not in repr(Database("postgresql://user:synthetic-secret@localhost/flexsetu"))
