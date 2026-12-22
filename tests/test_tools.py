import pytest

from search import Passage
from tools import NOT_FOUND, StoreTools, ToolError, rupees


class FakeIndex:
    def search(self, question):
        return [Passage("Free above Rs 499.", "shipping.md", "Charges", 0.1)]


@pytest.fixture
def tools(store):
    return StoreTools(store, FakeIndex())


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
    with pytest.raises(ToolError, match=NOT_FOUND):
        tools.get_order(order, email)


def test_search_docs_names_the_file(tools):
    assert tools.search_docs("shipping")["passages"][0]["file"] == "shipping.md"


def test_rupees():
    assert rupees(49_00) == "Rs 49"
    assert rupees(1234_50) == "Rs 1,234.50"
