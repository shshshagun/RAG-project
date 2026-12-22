import pytest
from conftest import TODAY
from fakes import FakeRazorpay

from approval import ApprovalGraph
from payments import Payments
from refunds import Refunds


@pytest.fixture
def razorpay():
    return FakeRazorpay()


@pytest.fixture
def refunds(store, razorpay):
    return Refunds(store, razorpay, lambda: TODAY)


@pytest.fixture
def approvals(refunds):
    return ApprovalGraph(refunds)


@pytest.fixture
def paid_order(store, razorpay):
    payments = Payments(store, razorpay)
    order = store.create_order("Asha", "asha@example.com", {1: 1})
    payments.payment_link(order)
    razorpay.pay("plink_1")
    return payments.check(store.order(order["number"]))


def test_an_approved_refund_is_sent_once(store, refunds, approvals, razorpay, paid_order):
    waiting = refunds.draft(paid_order, "Changed my mind")
    assert razorpay.refunds == {}
    done = approvals.decide(waiting["id"], True)
    assert (done["status"], done["razorpay_refund_id"]) == ("refunded", "rfnd_1")
    sent = razorpay.refunds[waiting["id"]]
    assert (sent["payment_id"], sent["amount"]) == ("pay_plink_1", 1999_00)
    assert store.order(paid_order["number"])["status"] == "refunded"
