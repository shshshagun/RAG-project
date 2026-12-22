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
