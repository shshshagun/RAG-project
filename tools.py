"""The actions the agents are allowed to take.

The email always comes from the sign-in, never from the model or the message.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from cart import MAX_PER_PRODUCT, cart_total, change
from errors import StoreError

INDIA = timezone(timedelta(hours=5, minutes=30))
NOT_FOUND = "No order with that ID belongs to this account."

# What the chat may tell a customer about their refund or cancellation request.
STILL_OPEN = "The team is still working on this request."
REFUND_REQUEST = {
    "waiting": "Waiting for a team member to decide.",
    "processing": STILL_OPEN,
    "failed": STILL_OPEN,
    "unknown": STILL_OPEN,
    "refunded": "Approved and refunded.",
    "rejected": "Rejected by the team. The order was not cancelled or refunded.",
}

ORDER_FIELDS = {
    "type": "object",
    "properties": {
        "order_id": {"type": "string", "description": "For example ORD-1001"},
    },
    "required": ["order_id"],
}


PRODUCT_ID = {"type": "integer", "description": "The ID from list_products"}


@dataclass(frozen=True)
class Tool:
    name: str
    label: str  # Shown in the chat while the tool runs
    description: str
    parameters: dict
    run: Callable[..., dict]


def rupees(paise):
    return f"Rs {paise / 100:,.2f}".removesuffix(".00")


def receipt(order, refund):
    """The proof of a finished refund, or None. Every value comes from the database."""
    if refund is None or refund["status"] != "refunded":
        return None
    sent = datetime.fromisoformat(refund["decided_at"]).astimezone(INDIA)
    return {
        "Order": order["id"],
        "Amount": rupees(refund["amount"]),
        "Refund ID": refund["razorpay_refund_id"] or "None (made-up demo payment)",
        "Original payment": order["payment_id"] or "None (made-up demo payment)",
        "Refunded on": f"{sent:%d %b %Y, %H:%M} IST",
    }


def product_facts(product):
    return {
        "product_id": product["id"],
        "name": product["name"],
        "category": product["category"],
        "price": rupees(product["price"]),
        "description": product["description"],
        "can_be_returned": bool(product["returnable"]),
    }


def refund_request(refund):
    return {"refund_request": REFUND_REQUEST[refund["status"]]} if refund else {}


def note(result, shown):
    """Remember the order of a receipt for the chat, and pass the result on."""
    if shown is not None and "receipt" in result:
        shown.append(result["receipt"]["Order"])
    return result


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
        orders = self.store.orders_of(email)[:10]
        requests = self.refunds.for_orders([order["number"] for order in orders])
        return {
            "orders": [
                {
                    "order_id": order["id"],
                    "status": order["status"].replace("_", " "),
                    "items": [item["name"] for item in order["items"]],
                    **refund_request(requests.get(order["number"])),
                }
                for order in orders
            ]
        }

    def get_order(self, order_id, email):
        order = self.find_order(order_id, email)
        refund = self.refunds.for_order(order["number"])
        proof = receipt(order, refund)
        return {
            "order_id": order["id"],
            "status": order["status"].replace("_", " "),
            "ordered_on": order["ordered_on"],
            "delivered_on": order["delivered_on"],
            "items": [f"{item['quantity']} x {item['name']}" for item in order["items"]],
            "shipping": rupees(order["shipping"]),
            "total": rupees(order["total"]),
            **refund_request(refund),
            **({"receipt": proof} if proof else {}),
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

    def list_products(self):
        return {"products": [product_facts(product) for product in self.store.products()]}

    def compare_products(self, product_ids):
        return {"products": [product_facts(self.find_product(item)) for item in product_ids[:3]]}

    def find_product(self, product_id):
        for product in self.store.products():
            if product["id"] == product_id:
                return product
        raise StoreError("There is no product with that ID.")

    def show_cart(self, cart):
        products = self.store.products()
        names = {product["id"]: product["name"] for product in products}
        items_total, shipping = cart_total(cart, products)
        return {
            "items": [
                {"product_id": item, "name": names[item], "quantity": count}
                for item, count in cart.items()
            ],
            "total": rupees(items_total + shipping) if cart else rupees(0),
        }

    def add_to_cart(self, cart, product_id, quantity):
        product = self.find_product(product_id)
        if quantity not in range(1, MAX_PER_PRODUCT + 1):
            raise StoreError(f"Choose a quantity from 1 to {MAX_PER_PRODUCT}.")
        if cart.get(product["id"], 0) + quantity > MAX_PER_PRODUCT:
            raise StoreError(f"The cart can hold {MAX_PER_PRODUCT} of each product.")
        change(cart, product["id"], int(quantity))
        return self.show_cart(cart)

    def remove_from_cart(self, cart, product_id):
        cart.pop(product_id, None)
        return self.show_cart(cart)

    def reorder(self, cart, order_id, email):
        """Put the items of an old order in the cart, at today's prices."""
        order = self.find_order(order_id, email)
        ids = {product["name"]: product["id"] for product in self.store.products()}
        for item in order["items"]:
            change(cart, ids[item["name"]], item["quantity"])
        return self.show_cart(cart)

    def shop_tools(self, email, cart):
        """Only the signed-in customer gets the cart tools. None of them places an order."""
        browse = [
            Tool(
                "list_products",
                "Looked at the products",
                "List every product with its ID, price, description and category.",
                {"type": "object", "properties": {}, "required": []},
                self.list_products,
            ),
            Tool(
                "compare_products",
                "Compared the products",
                "Get the facts about 2 or 3 products to compare them.",
                {
                    "type": "object",
                    "properties": {"product_ids": {"type": "array", "items": PRODUCT_ID}},
                    "required": ["product_ids"],
                },
                self.compare_products,
            ),
        ]
        if not email:
            return browse
        return [
            *browse,
            *self._shared_tools(email),
            Tool(
                "show_cart",
                "Looked at your cart",
                "Get the items and the total of the customer's cart.",
                {"type": "object", "properties": {}, "required": []},
                lambda: self.show_cart(cart),
            ),
            Tool(
                "add_to_cart",
                "Added to your cart",
                "Add more of a product to the cart. This does not place an order.",
                {
                    "type": "object",
                    "properties": {"product_id": PRODUCT_ID, "quantity": {"type": "integer"}},
                    "required": ["product_id", "quantity"],
                },
                lambda product_id, quantity: self.add_to_cart(cart, product_id, quantity),
            ),
            Tool(
                "remove_from_cart",
                "Removed from your cart",
                "Take a product out of the cart completely.",
                {
                    "type": "object",
                    "properties": {"product_id": PRODUCT_ID},
                    "required": ["product_id"],
                },
                lambda product_id: self.remove_from_cart(cart, product_id),
            ),
            Tool(
                "reorder",
                "Added a past order to your cart",
                "Add the items of one of the customer's old orders to the cart.",
                ORDER_FIELDS,
                lambda order_id: self.reorder(cart, order_id, email),
            ),
        ]

    def order_tools(self, email, shown=None):
        """shown collects the refunded orders, so that the chat can show their receipts."""
        return [
            *self._shared_tools(email, shown),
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
        order = self.find_order(order_id, email)
        refund = self.approvals.request(order, reason)
        if proof := receipt(order, refund):
            return {"result": "The order is cancelled and refunded in full.", "receipt": proof}
        if refund["status"] == "waiting":
            result = "Only a request was saved. A team member must approve it or reject it."
        else:
            result = "The refund has not gone through. The team will finish it."
        return {"result": f"{result} The order is not cancelled yet."}

    def cancel_order(self, order_id, email):
        """Cancelling is a full refund, so it follows the same rules."""
        order = self.find_order(order_id, email)
        if order["status"] == "awaiting_payment":
            raise StoreError("This order is not paid, so it can simply be left unpaid.")
        if order["status"] == "delivered":
            raise StoreError("This order was delivered, so the return rules apply instead.")
        return self.draft_refund(order_id, email, "Cancelled before delivery")

    def refund_tools(self, email, shown=None):
        return [
            *self._shared_tools(email, shown),
            Tool(
                "draft_refund",
                "Applied the refund rules",
                "Ask for a refund. The rules decide if it is sent now or needs the team.",
                {
                    "type": "object",
                    "properties": {
                        **ORDER_FIELDS["properties"],
                        "reason": {"type": "string", "description": "Customer's reason"},
                    },
                    "required": ["order_id", "reason"],
                },
                lambda order_id, reason: note(
                    self.draft_refund(order_id, email, reason), shown
                ),
            ),
            Tool(
                "cancel_order",
                "Applied the cancellation rules",
                "Cancel a paid order that is not delivered. The rules decide if it is refunded "
                "now or needs the team.",
                ORDER_FIELDS,
                lambda order_id: note(self.cancel_order(order_id, email), shown),
            ),
        ]

    def _shared_tools(self, email, shown=None):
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
                "List the signed-in customer's orders with status, items and refund requests.",
                {"type": "object", "properties": {}, "required": []},
                lambda: self.list_orders(email),
            ),
            Tool(
                "get_order",
                "Looked up the order",
                "Get the status, items, total and refund request of one order.",
                ORDER_FIELDS,
                lambda order_id: note(self.get_order(order_id, email), shown),
            ),
        ]
