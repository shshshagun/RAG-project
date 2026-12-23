import pytest
import requests
from fakes import FakeRazorpay

from errors import StoreError
from payments import ATTEMPTS, Payments, make_client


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


def test_razorpay_is_told_where_to_send_the_customer_back(store, razorpay):
    Payments(store, razorpay).payment_link(store.order(1004))
    assert "callback_url" not in razorpay.links["plink_1"]
    store.clear_payment_link(1004, "plink_1")
    Payments(store, razorpay, "https://example.com/orders").payment_link(store.order(1004))
    link = razorpay.links["plink_2"]
    assert (link["callback_url"], link["callback_method"]) == (
        "https://example.com/orders",
        "get",
    )


def test_coming_back_after_paying_confirms_the_order(store, payments, razorpay):
    payments.payment_link(store.order(1004))
    razorpay.pay("plink_1")
    order = payments.returned(razorpay.return_params("plink_1"))
    assert (order["id"], order["status"]) == ("ORD-1004", "confirmed")


@pytest.mark.parametrize("name", ["razorpay_payment_link_id", "razorpay_signature"])
def test_a_changed_return_address_is_refused(store, payments, razorpay, name):
    payments.payment_link(store.order(1004))
    razorpay.pay("plink_1")
    params = razorpay.return_params("plink_1")
    assert payments.returned({**params, name: "something-else"}) is None
    params.pop(name)
    assert payments.returned(params) is None
    assert store.order(1004)["status"] == "awaiting_payment"


def test_a_signed_return_still_needs_the_full_payment(store, payments, razorpay):
    payments.payment_link(store.order(1004))
    razorpay.pay("plink_1", amount=100)
    order = payments.returned(razorpay.return_params("plink_1"))
    assert order["status"] == "awaiting_payment"


class DroppingSession:
    """An internet connection that drops a few times before it works."""

    def __init__(self, drops):
        self.drops = drops
        self.calls = 0

    def post(self, url, **options):
        self.calls += 1
        if self.calls <= self.drops:
            raise requests.ConnectionError("dropped")
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"id": "plink_1", "short_url": "https://rzp.io/i/plink_1"}'
        return response


@pytest.fixture
def dropping_payments(store, monkeypatch):
    monkeypatch.setattr("razorpay.client.time.sleep", lambda seconds: None)

    def build(drops):
        client = make_client("rzp_test_example", "secret")
        client.session = DroppingSession(drops)
        return Payments(store, client)

    return build


def test_a_dropped_connection_is_tried_again(store, dropping_payments):
    payments = dropping_payments(drops=ATTEMPTS - 1)
    assert payments.payment_link(store.order(1004)).endswith("plink_1")


def test_it_stops_after_a_few_dropped_connections(store, dropping_payments):
    payments = dropping_payments(drops=100)
    with pytest.raises(StoreError, match="could not be reached"):
        payments.payment_link(store.order(1004))
    assert payments.client.session.calls == ATTEMPTS
