import pytest
from fakes import FakeRazorpay

from errors import StoreError
from payments import Payments, make_client


@pytest.fixture
def razorpay():
    return FakeRazorpay()


@pytest.fixture
def payments(store, razorpay):
    return Payments(store, razorpay)


def test_only_test_keys_are_accepted():
    assert make_client("rzp_test_example", "secret")
    assert make_client("", "") is None
    with pytest.raises(StoreError):
        make_client("rzp_" + "live_example", "secret")


def test_the_link_uses_the_amount_from_the_database(store, payments, razorpay):
    order = store.create_order("Asha", "asha@example.com", {5: 1})
    payments.payment_link(order)
    link = razorpay.links["plink_1"]
    assert (link["amount"], link["currency"]) == (448_00, "INR")
    assert "asha" not in str(link)


def test_the_same_link_is_reused(store, payments, razorpay):
    first = payments.payment_link(store.order(1004))
    assert payments.payment_link(store.order(1004)) == first
    assert len(razorpay.links) == 1


def test_a_paid_order_gets_no_link(store, payments):
    with pytest.raises(StoreError, match="does not need"):
        payments.payment_link(store.order(1001))


def test_missing_keys_and_failed_calls_are_explained(store):
    with pytest.raises(StoreError, match="switched off"):
        Payments(store, None).payment_link(store.order(1004))
    with pytest.raises(StoreError, match="could not be reached"):
        Payments(store, object()).payment_link(store.order(1004))
    assert store.order(1004)["payment_link_url"] is None


def test_an_order_is_confirmed_after_payment(store, payments, razorpay):
    payments.payment_link(store.order(1004))
    assert payments.check(store.order(1004))["status"] == "awaiting_payment"
    razorpay.pay("plink_1")
    order = payments.check(store.order(1004))
    assert (order["status"], order["payment_id"]) == ("confirmed", "pay_plink_1")


def test_a_payment_with_the_wrong_amount_is_not_accepted(store, payments, razorpay):
    payments.payment_link(store.order(1004))
    razorpay.pay("plink_1", amount=100)
    assert payments.check(store.order(1004))["status"] == "awaiting_payment"


def test_an_expired_link_is_replaced(store, payments, razorpay):
    payments.payment_link(store.order(1004))
    razorpay.links["plink_1"]["status"] = "expired"
    order = payments.check(store.order(1004))
    assert payments.payment_link(order).endswith("plink_2")


def test_an_order_without_a_link_is_left_alone(store, payments):
    assert payments.check(store.order(1004))["status"] == "awaiting_payment"
