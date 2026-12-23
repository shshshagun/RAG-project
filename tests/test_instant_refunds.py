"""New, unshipped orders are refunded at once. Everything else waits for a person."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from conftest import TODAY
from fakes import FakeRazorpay

from approval import ApprovalGraph
from database import NEW_ORDER_COLUMNS, Store
from errors import StoreError
from payments import Payments
from refunds import Refunds, in_instant_window
from tools import StoreTools

EMAIL = "asha@example.com"
NOON = datetime(2026, 6, 15, 12, tzinfo=timezone.utc)


@pytest.fixture
def razorpay():
    return FakeRazorpay()


@pytest.fixture
def tools(store, razorpay):
    refunds = Refunds(store, razorpay, lambda: TODAY)
    payments = Payments(store, razorpay)
    order = store.create_order("Asha", EMAIL, {1: 1})
    payments.payment_link(order)
    razorpay.pay("plink_1")
    payments.check(store.order(1031))
    return StoreTools(store, None, payments, refunds, ApprovalGraph(refunds))


def make_older(store, **age):
    placed = datetime.now(timezone.utc) - timedelta(**age)
    with store.connect() as db:
        db.execute("UPDATE orders SET placed_at = ?", (placed.isoformat(),))


@pytest.mark.parametrize(
    ("status", "placed_at", "instant"),
    [
        ("confirmed", NOON - timedelta(hours=12), True),
        ("confirmed", NOON - timedelta(hours=12, seconds=1), False),
        ("confirmed", None, False),
        ("shipped", NOON, False),
        ("delivered", NOON, False),
        ("awaiting_payment", NOON, False),
    ],
)
def test_the_twelve_hour_rule(status, placed_at, instant):
    order = {"status": status, "placed_at": placed_at and placed_at.isoformat()}
    assert in_instant_window(order, NOON) == instant


def test_a_new_order_is_cancelled_with_a_receipt(tools, razorpay):
    shown = []
    cancel = {tool.name: tool for tool in tools.refund_tools(EMAIL, shown)}["cancel_order"]
    result = cancel.run(order_id="ORD-1031")
    assert "refunded in full" in result["result"]
    assert result["receipt"]["Refund ID"] == "rfnd_1"
    assert result["receipt"]["Original payment"] == "pay_plink_1"
    assert result["receipt"]["Amount"] == "Rs 1,999"
    assert shown == ["ORD-1031"]
    assert tools.store.order(1031)["status"] == "refunded"
    assert tools.get_order("ORD-1031", EMAIL)["receipt"] == result["receipt"]
    with pytest.raises(StoreError, match="already been refunded"):
        cancel.run(order_id="ORD-1031")
    assert len(razorpay.refunds) == 1


def test_an_older_order_waits_for_the_team(tools, razorpay):
    make_older(tools.store, hours=13)
    result = tools.cancel_order("ORD-1031", EMAIL)
    assert "not cancelled yet" in result["result"] and "receipt" not in result
    assert razorpay.refunds == {}


def test_a_shipped_order_waits_for_the_team(tools, razorpay):
    assert tools.store.mark_shipped(1031)
    assert "not cancelled yet" in tools.cancel_order("ORD-1031", EMAIL)["result"]
    assert razorpay.refunds == {}


def test_asking_again_after_a_rejection_goes_to_the_team(tools, razorpay):
    order = tools.store.order(1031)
    tools.refunds.reject(tools.refunds.draft(order, "Test")["id"])
    assert "not cancelled yet" in tools.cancel_order("ORD-1031", EMAIL)["result"]
    assert razorpay.refunds == {}


def test_a_refund_without_an_answer_is_not_called_finished(tools, razorpay):
    razorpay.refund_error = ConnectionError()
    result = tools.cancel_order("ORD-1031", EMAIL)
    assert "has not gone through" in result["result"] and "receipt" not in result
    assert tools.refunds.for_order(1031)["status"] == "unknown"
    assert not tools.store.mark_shipped(1031)


def test_an_old_copy_of_an_order_cannot_be_refunded(tools, razorpay):
    order = tools.store.order(1031)
    tools.store.mark_shipped(1031)
    with pytest.raises(StoreError, match="just changed"):
        tools.approvals.request(order, "Too late")
    assert razorpay.refunds == {}


@pytest.mark.parametrize("number", [1001, 1004, 1006, 9999])
def test_only_paid_orders_can_be_shipped(store, number):
    before = store.order(number)
    assert not store.mark_shipped(number)
    assert store.order(number) == before


def test_an_order_is_never_both_shipped_and_refunded(tools, razorpay):
    order = tools.store.order(1031)

    def cancel():
        try:
            return tools.approvals.request(order, "Changed my mind")["status"] == "refunded"
        except StoreError:
            return False

    with ThreadPoolExecutor(2) as pool:
        cancelled = pool.submit(cancel)
        shipped = pool.submit(tools.store.mark_shipped, 1031)
    assert cancelled.result() != shipped.result()
    assert len(razorpay.refunds) == cancelled.result()


def test_an_older_database_keeps_its_orders(store, target):
    store.create_order("Asha", EMAIL, {1: 1})
    with store.connect() as db:
        for column in NEW_ORDER_COLUMNS:
            db.execute(f"ALTER TABLE orders DROP COLUMN {column}")
    after_update = Store(target, TODAY)
    assert after_update.order(1031)["placed_at"] is None
    assert after_update.create_order("Asha", EMAIL, {1: 1})["placed_at"]
