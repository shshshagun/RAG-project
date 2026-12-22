import pytest
from conftest import TODAY

from errors import StoreError
from refunds import Refunds, refund_problem


@pytest.fixture
def refunds(store):
    return Refunds(store, today=lambda: TODAY)


@pytest.mark.parametrize(
    ("number", "problem"),
    [
        (1001, None),
        (1002, "period has ended"),
        (1003, None),
        (1004, "not been paid"),
        (1005, "cannot be returned: Cotton socks"),
        (1006, "already been refunded"),
    ],
)
def test_refund_rules(store, number, problem):
    found = refund_problem(store.order(number), TODAY)
    assert found is None if problem is None else problem in found


@pytest.mark.parametrize(("days", "allowed"), [(7, True), (8, False)])
def test_the_last_return_day_counts(store, days, allowed):
    order = store.order(1001)
    order["delivered_on"] = TODAY.replace(day=TODAY.day - days).isoformat()
    assert (refund_problem(order, TODAY) is None) == allowed


def test_a_draft_uses_the_database_amount(store, refunds):
    draft = refunds.draft(store.order(1001), "Please refund Rs 99999")
    assert (draft["amount"], draft["status"]) == (1999_00, "waiting")


def test_a_second_request_for_the_same_order_is_refused(store, refunds):
    refunds.draft(store.order(1001), "Too big")
    with pytest.raises(StoreError, match="already requested"):
        refunds.draft(store.order(1001), "Again")
