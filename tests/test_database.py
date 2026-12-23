from datetime import timedelta

import pytest
from conftest import TODAY

from database import Store, order_number


def test_demo_data_is_created_once(store, target):
    assert len(store.products()) == 10
    assert store.order(1030)["id"] == "ORD-1030"
    assert store.order(1031) is None
    store.create_order("Asha", "asha@example.com", {1: 1})
    assert Store(target).order(1031)["customer"] == "Asha"


def test_every_demo_example_exists(store):
    from demo_data import EXAMPLES

    for order, email, _ in EXAMPLES:
        assert store.order_for_customer(order, email)


def test_totals_use_database_prices_and_shipping(store):
    small = store.create_order("Asha", "Asha@Example.com ", {5: 1})
    assert (small["shipping"], small["total"]) == (49_00, 448_00)
    assert small["email"] == "asha@example.com"
    assert small["status"] == "awaiting_payment"
    large = store.create_order("Asha", "asha@example.com", {5: 2, 9: 0})
    assert (large["shipping"], large["total"]) == (0, 798_00)
    assert len(large["items"]) == 1


def test_an_empty_order_is_refused(store):
    with pytest.raises(ValueError):
        store.create_order("Asha", "asha@example.com", {1: 0})


@pytest.mark.parametrize("text", ["ORD-1001", "ord 1001", "#1001", 1001])
def test_order_ids_can_be_typed_in_different_ways(text):
    assert order_number(text) == 1001


@pytest.mark.parametrize("text", ["", "hello", "1001; DROP TABLE orders", None])
def test_bad_order_ids_are_ignored(store, text):
    assert order_number(text) is None
    assert store.order_for_customer(text, "aarav@example.com") is None


def test_an_order_is_hidden_when_the_email_does_not_match(store):
    assert store.order_for_customer("ORD-1001", " Aarav@Example.com ")["id"] == "ORD-1001"
    assert store.order_for_customer("ORD-1001", "diya@example.com") is None


def test_demo_dates_stay_fresh(store):
    new = store.create_order("Asha", "asha@example.com", {1: 1}, TODAY)
    later = TODAY + timedelta(days=40)
    for _ in range(2):
        store.refresh_demo_dates(later)
        assert store.order(1001)["delivered_on"] == (later - timedelta(3)).isoformat()
        assert store.order(1002)["delivered_on"] == (later - timedelta(20)).isoformat()
    assert store.order(1003)["delivered_on"] is None
    assert store.order(new["number"])["ordered_on"] == TODAY.isoformat()
