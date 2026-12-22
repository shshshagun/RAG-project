"""The actions the agents are allowed to take. Each one checks the customer first."""

from dataclasses import dataclass
from typing import Callable

NOT_FOUND = "No order matches that order ID and email address."

ORDER_FIELDS = {
    "type": "object",
    "properties": {
        "order_id": {"type": "string", "description": "For example ORD-1001"},
        "email": {"type": "string", "description": "The email used for the order"},
    },
    "required": ["order_id", "email"],
}


class ToolError(Exception):
    """A problem the agent can safely explain to the customer."""


@dataclass(frozen=True)
class Tool:
    name: str
    label: str  # Shown in the chat while the tool runs
    description: str
    parameters: dict
    run: Callable[..., dict]


def rupees(paise):
    return f"Rs {paise / 100:,.2f}".removesuffix(".00")


class StoreTools:
    def __init__(self, store, index):
        self.store = store
        self.index = index

    def find_order(self, order_id, email):
        order = self.store.order_for_customer(order_id, email)
        if order is None:
            # The same message for both cases, so nobody can guess valid order IDs.
            raise ToolError(NOT_FOUND)
        return order

    def search_docs(self, question):
        return {
            "passages": [
                {"file": passage.source, "text": passage.text}
                for passage in self.index.search(question)
            ]
        }

    def get_order(self, order_id, email):
        order = self.find_order(order_id, email)
        return {
            "order_id": order["id"],
            "status": order["status"].replace("_", " "),
            "ordered_on": order["ordered_on"],
            "delivered_on": order["delivered_on"],
            "items": [f"{item['quantity']} x {item['name']}" for item in order["items"]],
            "shipping": rupees(order["shipping"]),
            "total": rupees(order["total"]),
        }

    def order_tools(self):
        return [self._search_docs_tool(), self._get_order_tool()]

    def _search_docs_tool(self):
        return Tool(
            "search_docs",
            "Searched the store documents",
            "Search the store's policies, for example shipping or payment rules.",
            {
                "type": "object",
                "properties": {"question": {"type": "string"}},
                "required": ["question"],
            },
            self.search_docs,
        )

    def _get_order_tool(self):
        return Tool(
            "get_order",
            "Looked up the order",
            "Get the status, items and total of one order.",
            ORDER_FIELDS,
            self.get_order,
        )
