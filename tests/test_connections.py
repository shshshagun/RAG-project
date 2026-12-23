import os

import psycopg
import pytest

from connections import INTEGRITY_ERRORS
from database import Store
from errors import StoreError

only_postgres = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="needs TEST_DATABASE_URL"
)


def test_an_error_undoes_all_changes(store):
    with pytest.raises(ZeroDivisionError), store.connect() as db:
        db.execute("UPDATE orders SET status = 'shipped' WHERE number = ?", (1001,))
        raise ZeroDivisionError
    assert store.order(1001)["status"] == "delivered"


def test_a_missing_customer_breaks_a_rule(store):
    with pytest.raises(INTEGRITY_ERRORS), store.connect() as db:
        db.execute("UPDATE orders SET customer_id = ? WHERE number = ?", (999, 1001))


def test_order_numbers_start_again_after_a_reset(store):
    store.create_order("Asha", "asha@example.com", {1: 1})
    store.reset()
    assert store.order(1031) is None
    assert store.create_order("Asha", "asha@example.com", {1: 1})["number"] == 1031


@only_postgres
def test_a_database_with_other_tables_is_left_alone(target):
    with psycopg.connect(target, autocommit=True) as db:
        db.execute("CREATE TABLE orders (note TEXT)")
    with pytest.raises(StoreError, match="empty database"):
        Store(target)


@only_postgres
def test_a_connection_that_the_server_closed_is_replaced(store, target):
    store.products()
    with psycopg.connect(target, autocommit=True) as db:
        db.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = current_database() AND pid != pg_backend_pid()"
        )
    assert len(store.products()) == 10
