"""Razorpay payments, in test mode only. No real money can move."""

import uuid

import razorpay
from razorpay.errors import SignatureVerificationError

from errors import StoreError

TIMEOUT = 10  # seconds
ATTEMPTS = 3


def make_client(key_id, key_secret):
    """Create the Razorpay client. Live keys are refused."""
    if not key_id or not key_secret:
        return None
    if not key_id.startswith("rzp_test_"):
        raise StoreError("Only Razorpay test keys (rzp_test_...) are allowed.")
    client = razorpay.Client(auth=(key_id, key_secret), max_retries=ATTEMPTS)
    # Try again after a dropped connection. This is safe: an order keeps only one
    # payment link, and every try of a refund sends the same idempotency key.
    client.enable_retry(True)
    return client


class Payments:
    def __init__(self, store, client, return_url=None):
        self.store = store
        self.client = client
        self.return_url = return_url  # Where Razorpay sends the customer after paying

    def payment_link(self, order):
        """Return the order's payment link, creating it the first time."""
        if order["status"] != "awaiting_payment":
            raise StoreError("This order does not need a payment.")
        if order["payment_link_url"]:
            return order["payment_link_url"]
        go_back = (
            {"callback_url": self.return_url, "callback_method": "get"}
            if self.return_url
            else {}
        )
        link = self._call(
            "create",
            {
                "amount": order["total"],  # Always the amount saved in our database
                "currency": "INR",
                "accept_partial": False,
                # Random, because demo order numbers start again after a reset.
                "reference_id": uuid.uuid4().hex,
                "description": f"ResolveAI demo order {order['id']}",
                "notify": {"sms": False, "email": False},
                "reminder_enable": False,
                **go_back,
            },
        )
        return self.store.save_payment_link(
            order["number"], link["id"], link["short_url"]
        )

    def check(self, order):
        """Ask Razorpay whether the order is paid, and return the updated order."""
        if order["status"] != "awaiting_payment" or not order["payment_link_id"]:
            return order
        link = self._call("fetch", order["payment_link_id"])
        if link["status"] in ("expired", "cancelled"):
            self.store.clear_payment_link(order["number"], link["id"])
        payment_id = captured_payment(link, order["total"])
        if payment_id:
            self.store.mark_paid(order["number"], payment_id)
        return self.store.order(order["number"])

    def returned(self, params):
        """Return the updated order of a customer who comes back after paying.

        The signature proves that Razorpay made this web address. Without it,
        anyone could type an address that opens another customer's order.
        """
        if self.client is None:
            return None
        names = ("id", "reference_id", "status")
        signed = {f"payment_link_{n}": params.get(f"razorpay_payment_link_{n}", "") for n in names}
        for name in ("razorpay_payment_id", "razorpay_signature"):
            signed[name] = params.get(name, "")
        try:
            self.client.utility.verify_payment_link_signature(signed)
        except SignatureVerificationError:
            return None
        order = self.store.order_for_link(signed["payment_link_id"])
        return self.check(order) if order else None

    def _call(self, action, value):
        if self.client is None:
            raise StoreError("Payments are switched off: Razorpay test keys are missing.")
        try:
            return getattr(self.client.payment_link, action)(value, timeout=TIMEOUT)
        except Exception as error:
            raise StoreError("Razorpay could not be reached. Please try again.") from error


def captured_payment(link, total):
    """Return the payment ID only if the full amount really arrived."""
    if link["status"] != "paid" or link["currency"] != "INR":
        return None
    for payment in link["payments"] or []:
        if payment["status"] == "captured" and payment["amount"] == total:
            return payment["payment_id"]
    return None
