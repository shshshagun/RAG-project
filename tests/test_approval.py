import pytest
from conftest import TODAY

from approval import ApprovalGraph
from refunds import Refunds


@pytest.fixture
def refunds(store):
    return Refunds(store, today=lambda: TODAY)


@pytest.fixture
def waiting(store, refunds):
    return refunds.draft(store.order(1001), "Too big")["id"]


def test_the_graph_waits_for_a_person(refunds, waiting):
    approvals = ApprovalGraph(refunds)
    approvals.start(waiting)
    state = approvals.graph.get_state(approvals._thread(waiting))
    assert state.next == ("ask_person",)
    assert refunds.get(waiting)["status"] == "waiting"


def test_a_rejected_request_can_be_made_again(store, refunds, waiting):
    assert ApprovalGraph(refunds).decide(waiting, False)["status"] == "rejected"
    assert refunds.draft(store.order(1001), "Again")["status"] == "waiting"


@pytest.mark.parametrize("answer", ["yes", 1])
def test_only_a_clear_yes_approves(refunds, waiting, answer):
    assert ApprovalGraph(refunds).decide(waiting, answer)["status"] == "rejected"


def test_a_paused_request_survives_a_restart(refunds, waiting):
    ApprovalGraph(refunds).start(waiting)
    after_restart = ApprovalGraph(refunds)
    assert after_restart.decide(waiting, False)["status"] == "rejected"


def test_a_demo_order_is_refunded_without_calling_razorpay(store, refunds, waiting):
    refund = ApprovalGraph(refunds).decide(waiting, True)
    assert refund["status"] == "refunded"
    assert refund["razorpay_refund_id"] is None
    assert "nothing was sent" in refund["note"]
    assert store.order(1001)["status"] == "refunded"
