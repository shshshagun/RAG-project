import pytest
from fakes import FakeRazorpay

from errors import StoreError
from payments import Payments
from refunds import Refunds
from search import Passage
from tools import NOT_FOUND, StoreTools, rupees


class FakeIndex:
    def search(self, question):
        return [Passage("Free above Rs 499.", "shipping.md", "Charges", 0.1)]


@pytest.fixture
def tools(store):
    payments = Payments(store, FakeRazorpay())
    return StoreTools(store, FakeIndex(), payments, Refunds(store), approvals=None)


def test_get_order_returns_a_summary_without_the_email(tools):
    order = tools.get_order("ORD-1003", "kabir@example.com")
    assert order["status"] == "shipped"
    assert order["items"] == ["1 x Cotton T-shirt", "1 x Laptop backpack"]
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


def test_the_chat_sees_what_happened_to_a_refund_request(tools):
    email = "kabir@example.com"
    order = tools.store.order(1003)
    assert "refund_request" not in tools.get_order("ORD-1003", email)

    def shown():
        listed = {row["order_id"]: row for row in tools.list_orders(email)["orders"]}
        assert "refund_request" not in listed["ORD-1023"]
        found = tools.get_order("ORD-1003", email)
        assert found["refund_request"] == listed["ORD-1003"]["refund_request"]
        return found["status"], found["refund_request"].split()[0]

    first = tools.refunds.draft(order, "Changed my mind")
    assert shown() == ("shipped", "Waiting")
    tools.refunds.reject(first["id"])
    assert shown() == ("shipped", "Rejected")
    second = tools.refunds.draft(order, "Please look again")
    assert shown() == ("shipped", "Waiting")
    tools.refunds.send(second["id"])
    assert shown() == ("refunded", "Approved")


def test_the_cart_uses_database_prices_and_limits(tools):
    cart = {}
    assert tools.add_to_cart(cart, 5, 2)["total"] == "Rs 798"
    for quantity in (4, 0, -1, 1.5):
        with pytest.raises(StoreError):
            tools.add_to_cart(cart, 5, quantity)
    with pytest.raises(StoreError, match="no product"):
        tools.add_to_cart(cart, 99, 1)
    assert cart == {5: 2}
    assert tools.remove_from_cart(cart, 5) == {"items": [], "total": "Rs 0"}


def test_an_old_order_can_be_added_to_the_cart(tools):
    cart = {5: 5}
    tools.reorder(cart, "ORD-1003", "kabir@example.com")
    assert cart == {5: 5, 6: 1}
    with pytest.raises(StoreError, match=NOT_FOUND):
        tools.reorder(cart, "ORD-1001", "kabir@example.com")


def test_products_are_compared_with_store_facts(tools):
    watch, headphones = tools.compare_products([2, 1])["products"]
    assert (watch["price"], headphones["price"]) == ("Rs 2,499", "Rs 1,999")


def test_visitors_can_only_browse_and_no_tool_places_an_order(tools):
    names = [tool.name for tool in tools.shop_tools(None, {})]
    assert names == ["list_products", "compare_products"]
    everything = [tool.name for tool in tools.shop_tools("a@example.com", {})]
    assert not [name for name in everything if "place" in name or "price" in name]


def test_the_model_cannot_choose_the_customer(tools):
    email = "a@example.com"
    offered = [tools.order_tools(email), tools.refund_tools(email), tools.shop_tools(email, {})]
    for tool in sum(offered, []):
        assert "email" not in tool.parameters["properties"]


def test_a_payment_link_needs_the_matching_email(tools):
    link = tools.create_payment_link("ORD-1004", "meera@example.com")
    assert link["amount"] == "Rs 699"
    with pytest.raises(StoreError, match=NOT_FOUND):
        tools.create_payment_link("ORD-1004", "aarav@example.com")
