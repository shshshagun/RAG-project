import pytest
from conftest import TODAY
from fakes import FakeRazorpay
from razorpay.errors import BadRequestError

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


def test_a_rejected_refund_is_never_sent(store, refunds, approvals, razorpay, paid_order):
    waiting = refunds.draft(paid_order, "Changed my mind")
    approvals.decide(waiting["id"], False)
    approvals.decide(waiting["id"], True)  # Too late: it is already closed.
    assert razorpay.refunds == {}
    assert store.order(paid_order["number"])["status"] == "confirmed"


def test_approving_twice_sends_one_refund(refunds, approvals, razorpay, paid_order):
    waiting = refunds.draft(paid_order, "Changed my mind")
    approvals.decide(waiting["id"], True)
    approvals.decide(waiting["id"], True)
    assert len(razorpay.refunds) == 1


def test_retry_after_a_lost_answer_does_not_refund_twice(
    refunds, approvals, razorpay, paid_order
):
    waiting = refunds.draft(paid_order, "Changed my mind")
    razorpay.refund_error = TimeoutError()
    assert approvals.decide(waiting["id"], True)["status"] == "unknown"
    # It may have been sent, so it cannot be rejected any more.
    assert approvals.decide(waiting["id"], False)["status"] == "unknown"
    razorpay.refund_error = None
    done = approvals.decide(waiting["id"], True)
    assert (done["status"], done["razorpay_refund_id"]) == ("refunded", "rfnd_1")
    assert len(razorpay.refunds) == 1


def test_a_refused_refund_leaves_the_order_unchanged(
    store, refunds, approvals, razorpay, paid_order
):
    waiting = refunds.draft(paid_order, "Changed my mind")
    razorpay.refund_error = BadRequestError("not enough balance")
    refund = approvals.decide(waiting["id"], True)
    assert refund["status"] == "failed"
    assert "not enough balance" in refund["note"]
    assert store.order(paid_order["number"])["status"] == "confirmed"


def test_missing_keys_do_not_mark_a_real_payment_as_refunded(store, paid_order):
    refunds = Refunds(store, None, lambda: TODAY)
    waiting = refunds.draft(paid_order, "Changed my mind")
    assert ApprovalGraph(refunds).decide(waiting["id"], True)["status"] == "failed"


def test_a_refund_interrupted_by_a_restart_becomes_unknown(store, refunds, paid_order):
    waiting = refunds.draft(paid_order, "Changed my mind")
    with store.connect() as db:
        db.execute("UPDATE refunds SET status = 'processing'")
    assert Refunds(store).get(waiting["id"])["status"] == "unknown"


def test_a_refused_retry_does_not_prove_that_nothing_was_sent(
    refunds, approvals, razorpay, paid_order
):
    waiting = refunds.draft(paid_order, "Changed my mind")
    razorpay.refund_error = TimeoutError()
    approvals.decide(waiting["id"], True)
    razorpay.refund_error = BadRequestError("still in progress")
    assert approvals.decide(waiting["id"], True)["status"] == "unknown"
    assert approvals.decide(waiting["id"], False)["status"] == "unknown"
