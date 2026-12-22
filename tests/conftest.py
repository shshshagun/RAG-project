from datetime import date

import pytest

from database import Store

TODAY = date(2026, 6, 15)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "store.db", TODAY)
