"""Refund rules and refund requests. The model can only ask for a refund."""

import sqlite3
import uuid
from datetime import date, datetime, timezone

from errors import StoreError

RETURN_DAYS = 7


def refund_problem(order, today):
    """Return the reason an order cannot be refunded, or None if it can."""
    if order["status"] == "awaiting_payment":
        return "This order has not been paid, so there is nothing to refund."
    if order["status"] == "refunded":
        return "This order has already been refunded."
    if order["status"] != "delivered":
        return None  # Paid but not delivered yet: it can still be cancelled.
    if (today - date.fromisoformat(order["delivered_on"])).days > RETURN_DAYS:
        return f"The {RETURN_DAYS} day return period has ended."
    blocked = [item["name"] for item in order["items"] if not item["returnable"]]
    if blocked:
        return f"This cannot be returned: {', '.join(blocked)}."
    return None


class Refunds:
    def __init__(self, store, today=date.today):
        self.store = store
        self.today = today

    def draft(self, order, reason):
        """Save a refund request. Nothing is sent until a person approves it."""
        problem = refund_problem(order, self.today())
        if problem:
            raise StoreError(problem)
        refund_id = uuid.uuid4().hex
        try:
            with self.store.connect() as db:
                db.execute(
                    "INSERT INTO refunds "
                    "(id, order_number, amount, reason, status, created_at) "
                    "VALUES (?, ?, ?, ?, 'waiting', ?)",
                    (refund_id, order["number"], order["total"], reason[:300], now()),
                )
        except sqlite3.IntegrityError:
            raise StoreError("A refund was already requested for this order.") from None
        return self.get(refund_id)

    def get(self, refund_id):
        with self.store.connect() as db:
            row = db.execute("SELECT * FROM refunds WHERE id = ?", (refund_id,)).fetchone()
        return dict(row) if row else None

    def all(self):
        with self.store.connect() as db:
            rows = db.execute("SELECT * FROM refunds ORDER BY created_at DESC")
            return [dict(row) for row in rows]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
