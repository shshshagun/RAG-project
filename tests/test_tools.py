import pytest
from fakes import FakeRazorpay

from errors import StoreError
from payments import Payments
from search import Passage
from tools import NOT_FOUND, StoreTools, rupees


class FakeIndex:
    def search(self, question):
        return [Passage("Free above Rs 499.", "shipping.md", "Charges", 0.1)]


@pytest.fixture
def tools(store):
    payments = Payments(store, FakeRazorpay())
    return StoreTools(store, FakeIndex(), payments, refunds=None, approvals=None)


def test_get_order_returns_a_summary_without_the_email(tools):
    order = tools.get_order("ORD-1003", "kabir@example.com")
    assert order["status"] == "shipped"
    assert order["items"] == ["1 x Laptop backpack", "1 x Cotton T-shirt"]
    assert order["total"] == "Rs 1,548"
    assert "kabir" not in str(order)


@pytest.mark.parametrize(
    ("order", "email"),
    [("ORD-1001", "diya@example.com"), ("ORD-9999", "aarav@example.com")],
)
def test_wrong_email_and_missing_order_look_the_same(tools, order, email):
    with pytest.raises(StoreError, match=NOT_FOUND):
        tools.get_order(order, email)


def test_search_docs_names_the_file(tools):
    assert tools.search_docs("shipping")["passages"][0]["file"] == "shipping.md"


def test_rupees():
    assert rupees(49_00) == "Rs 49"
    assert rupees(1234_50) == "Rs 1,234.50"


def test_a_customer_sees_only_their_own_orders(tools):
    orders = tools.list_orders("kabir@example.com")["orders"]
    assert [order["order_id"] for order in orders] == ["ORD-1023", "ORD-1003"]
    assert tools.list_orders("nobody@example.com") == {"orders": []}


def test_the_model_cannot_choose_the_customer(tools):
    for tool in [*tools.order_tools("a@example.com"), *tools.refund_tools("a@example.com")]:
        assert "email" not in tool.parameters["properties"]


def test_a_payment_link_needs_the_matching_email(tools):
    link = tools.create_payment_link("ORD-1004", "meera@example.com")
    assert link["amount"] == "Rs 699"
    with pytest.raises(StoreError, match=NOT_FOUND):
        tools.create_payment_link("ORD-1004", "aarav@example.com")
