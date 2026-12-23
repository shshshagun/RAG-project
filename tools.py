"""The actions the agents are allowed to take.

The email always comes from the sign-in, never from the model or the message.
"""

from dataclasses import dataclass
from typing import Callable

from errors import StoreError

NOT_FOUND = "No order with that ID belongs to this account."

ORDER_FIELDS = {
    "type": "object",
    "properties": {
        "order_id": {"type": "string", "description": "For example ORD-1001"},
    },
    "required": ["order_id"],
}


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
    def __init__(self, store, index, payments, refunds, approvals):
        self.store = store
        self.index = index
        self.payments = payments
        self.refunds = refunds
        self.approvals = approvals

    def find_order(self, order_id, email):
        order = self.store.order_for_customer(order_id, email)
        if order is None:
            # The same message for both cases, so nobody can guess valid order IDs.
            raise StoreError(NOT_FOUND)
        return order

    def search_docs(self, question):
        return {
            "passages": [
                {"file": passage.source, "text": passage.text}
                for passage in self.index.search(question)
            ]
        }

    def list_orders(self, email):
        return {
            "orders": [
                {
                    "order_id": order["id"],
                    "status": order["status"].replace("_", " "),
                    "items": [item["name"] for item in order["items"]],
                }
                for order in self.store.orders_of(email)[:10]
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

    def create_payment_link(self, order_id, email):
        order = self.find_order(order_id, email)
        return {
            "payment_link": self.payments.payment_link(order),
            "amount": rupees(order["total"]),
        }

    def check_payment(self, order_id, email):
        order = self.payments.check(self.find_order(order_id, email))
        return {
            "paid": order["status"] != "awaiting_payment",
            "status": order["status"].replace("_", " "),
        }

    def order_tools(self, email):
        return [
            *self._shared_tools(email),
            Tool(
                "create_payment_link",
                "Created a payment link",
                "Get the Razorpay test payment link for an unpaid order.",
                ORDER_FIELDS,
                lambda order_id: self.create_payment_link(order_id, email),
            ),
            Tool(
                "check_payment",
                "Checked the payment",
                "Check with Razorpay whether an order has been paid.",
                ORDER_FIELDS,
                lambda order_id: self.check_payment(order_id, email),
            ),
        ]

    def draft_refund(self, order_id, email, reason):
        refund = self.refunds.draft(self.find_order(order_id, email), reason)
        self.approvals.start(refund["id"])
        return {
            "result": "Refund request saved. A team member must approve it first.",
            "amount": rupees(refund["amount"]),
        }

    def refund_tools(self, email):
        return [
            *self._shared_tools(email),
            Tool(
                "draft_refund",
                "Asked the team to approve a refund",
                "Check the refund rules and ask a team member to approve a refund.",
                {
                    "type": "object",
                    "properties": {
                        **ORDER_FIELDS["properties"],
                        "reason": {"type": "string", "description": "Customer's reason"},
                    },
                    "required": ["order_id", "reason"],
                },
                lambda order_id, reason: self.draft_refund(order_id, email, reason),
            ),
        ]

    def _shared_tools(self, email):
        return [
            Tool(
                "search_docs",
                "Searched the store documents",
                "Search the store's policies, for example shipping or payment rules.",
                {
                    "type": "object",
                    "properties": {"question": {"type": "string"}},
                    "required": ["question"],
                },
                self.search_docs,
            ),
            Tool(
                "list_orders",
                "Listed your orders",
                "List the signed-in customer's orders with their status and items.",
                {"type": "object", "properties": {}, "required": []},
                lambda: self.list_orders(email),
            ),
            Tool(
                "get_order",
                "Looked up the order",
                "Get the status, items and total of one order.",
                ORDER_FIELDS,
                lambda order_id: self.get_order(order_id, email),
            ),
        ]
