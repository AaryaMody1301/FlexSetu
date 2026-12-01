"""Opt-in real PostgreSQL tests, isolated in disposable test-only schemas."""
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from psycopg import sql

from flexsetu.database import Database


def pytest_addoption(parser):
    parser.addoption(
        "--require-postgres", action="store_true", default=False,
        help="Fail instead of skipping when FLEXSETU_TEST_DATABASE_URL is missing.",
    )


def pytest_configure(config):
    config.addinivalue_line("markers", "postgres: requires a real local PostgreSQL test database")
    if config.getoption("--require-postgres") and not os.getenv("FLEXSETU_TEST_DATABASE_URL"):
        raise pytest.UsageError("--require-postgres requires FLEXSETU_TEST_DATABASE_URL.")


@pytest.fixture(scope="session")
def postgres_url():
    url = os.getenv("FLEXSETU_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Real PostgreSQL not configured; set FLEXSETU_TEST_DATABASE_URL.")
    # Refuse a non-test database before opening a connection or creating anything.
    if not re.fullmatch(r"[a-z][a-z0-9_]*_test", urlsplit(url).path.removeprefix("/")):
        pytest.fail("FLEXSETU_TEST_DATABASE_URL must name a dedicated database ending in _test.")
    Database(url)  # Applies the application's loopback-only connection policy.
    return url


@pytest.fixture
def dataset():
    path = Path(__file__).resolve().parents[1] / "fixtures" / "phase1_shortage_001.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def pg_db(postgres_url):
    admin = Database(postgres_url)
    schema = "fs_test_" + uuid4().hex
    with admin.connect() as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    db = Database(postgres_url, schema=schema)
    try:
        db.migrate()
        yield db
    finally:
        # Drop only the unique schema this fixture created, never the DB/public.
        assert re.fullmatch(r"fs_test_[0-9a-f]{32}", schema)
        with admin.connect() as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


@pytest.fixture
def seeded_db(pg_db, dataset):
    from flexsetu.importing import import_dataset
    import_dataset(pg_db, dataset)
    return pg_db
