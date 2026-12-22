"""Razorpay payments, in test mode only. No real money can move."""

import uuid

import razorpay

from errors import StoreError

TIMEOUT = 20  # seconds


def make_client(key_id, key_secret):
    """Create the Razorpay client. Live keys are refused."""
    if not key_id or not key_secret:
        return None
    if not key_id.startswith("rzp_test_"):
        raise StoreError("Only Razorpay test keys (rzp_test_...) are allowed.")
    return razorpay.Client(auth=(key_id, key_secret))


class Payments:
    def __init__(self, store, client):
        self.store = store
        self.client = client

    def payment_link(self, order):
        """Return the order's payment link, creating it the first time."""
        if order["status"] != "awaiting_payment":
            raise StoreError("This order does not need a payment.")
        if order["payment_link_url"]:
            return order["payment_link_url"]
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
