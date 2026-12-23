import os
from datetime import date

import psycopg
import pytest

from database import Store

TODAY = date(2026, 6, 15)


@pytest.fixture
def target(tmp_path):
    """A SQLite file, or an emptied Postgres database if TEST_DATABASE_URL is set."""
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        return str(tmp_path / "store.db")
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("DROP SCHEMA public CASCADE")
        db.execute("CREATE SCHEMA public")
    return url


@pytest.fixture
def store(target):
    return Store(target, TODAY)
