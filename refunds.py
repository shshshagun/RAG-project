"""Refund rules and refund requests. The rules decide, never the model."""

import uuid
from datetime import date, datetime, timedelta, timezone

from razorpay.errors import BadRequestError

from connections import INTEGRITY_ERRORS
from database import now
from errors import StoreError
from payments import TIMEOUT

RETURN_DAYS = 7
INSTANT_HOURS = 12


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


def in_instant_window(order, moment):
    """Whether an order is paid, not shipped and at most 12 hours old."""
    if order["status"] != "confirmed" or not order["placed_at"]:
        return False
    age = moment - datetime.fromisoformat(order["placed_at"])
    return age <= timedelta(hours=INSTANT_HOURS)


class Refunds:
    def __init__(self, store, client=None, today=date.today):
        self.store = store
        self.client = client
        self.today = today
        with store.connect() as db:
            # The app stopped in the middle of sending, so the result is not known.
            db.execute("UPDATE refunds SET status = 'unknown' WHERE status = 'processing'")

    def needs_approval(self, order):
        """Only the first request for a new, unshipped order skips the team."""
        instant = in_instant_window(order, datetime.now(timezone.utc))
        return not instant or self.for_order(order["number"]) is not None

    def draft(self, order, reason):
        """Save a refund request. Nothing is sent yet."""
        problem = refund_problem(order, self.today())
        if problem:
            raise StoreError(problem)
        refund_id = uuid.uuid4().hex
        try:
            with self.store.connect() as db:
                if not self.store.lock_order(db, order["number"], order["status"]):
                    raise StoreError("This order has just changed. Please try again.")
                db.execute(
                    "INSERT INTO refunds "
                    "(id, order_number, amount, reason, status, created_at) "
                    "VALUES (?, ?, ?, ?, 'waiting', ?)",
                    (refund_id, order["number"], order["total"], reason[:300], now()),
                )
        except INTEGRITY_ERRORS:
            raise StoreError("A refund was already requested for this order.") from None
        return self.get(refund_id)

    def reject(self, refund_id):
        """Close a request. A refund that may have been sent cannot be rejected."""
        self._change(refund_id, ("waiting", "failed"), "rejected")

    def send(self, refund_id):
        """Refund an approved request."""
        before = self.get(refund_id)["status"]
        if not self._change(refund_id, ("waiting", "failed", "unknown"), "processing"):
            return  # Someone else already handled it.
        refund = self.get(refund_id)
        order = self.store.order(refund["order_number"])
        if order["demo_payment"]:
            note = "Made-up demo payment, so nothing was sent to Razorpay."
            return self._refunded(refund, None, note)
        if self.client is None:
            return self._finish(refund_id, "failed", "Razorpay test keys are missing.")
        try:
            result = self.client.payment.refund(
                order["payment_id"],
                {"amount": refund["amount"]},
                # The same key on every try, so Razorpay refunds only once.
                headers={"X-Refund-Idempotency": refund_id},
                timeout=TIMEOUT,
            )
        except BadRequestError as error:
            # An earlier try may have worked, so this answer does not settle it.
            status = "unknown" if before == "unknown" else "failed"
            return self._finish(refund_id, status, f"Razorpay refused: {error}")
        except Exception:
            # The refund may or may not have gone through, so never assume either.
            note = "No clear answer from Razorpay. Try again to find out."
            return self._finish(refund_id, "unknown", note)
        if result.get("status") == "failed":
            return self._finish(refund_id, "failed", "Razorpay could not refund this.")
        self._refunded(refund, result["id"], "Sent through Razorpay test mode.")

    def _refunded(self, refund, razorpay_refund_id, note):
        with self.store.connect() as db:
            db.execute(
                "UPDATE orders SET status = 'refunded' WHERE number = ?",
                (refund["order_number"],),
            )
            db.execute(
                "UPDATE refunds SET status = 'refunded', note = ?, "
                "razorpay_refund_id = ? WHERE id = ?",
                (note, razorpay_refund_id, refund["id"]),
            )

    def _change(self, refund_id, allowed, status):
        """Move a request to a new status, only from one of the allowed ones."""
        marks = ", ".join("?" for _ in allowed)
        with self.store.connect() as db:
            changed = db.execute(
                f"UPDATE refunds SET status = ?, decided_at = ? "
                f"WHERE id = ? AND status IN ({marks})",
                (status, now(), refund_id, *allowed),
            )
            return changed.rowcount == 1

    def _finish(self, refund_id, status, note):
        with self.store.connect() as db:
            db.execute(
                "UPDATE refunds SET status = ?, note = ? WHERE id = ?",
                (status, note, refund_id),
            )

    def get(self, refund_id):
        with self.store.connect() as db:
            row = db.execute("SELECT * FROM refunds WHERE id = ?", (refund_id,)).fetchone()
        return dict(row) if row else None

    def for_order(self, number):
        """Return the newest refund request for an order, or None."""
        return self.for_orders([number]).get(number)

    def for_orders(self, numbers):
        """Return {order number: newest refund request}, using one query."""
        if not numbers:
            return {}
        marks = ", ".join("?" for _ in numbers)
        with self.store.connect() as db:
            rows = db.execute(
                # An order has at most one request that was not rejected: the newest.
                # It comes last here, so it replaces the older ones below.
                f"SELECT * FROM refunds WHERE order_number IN ({marks}) "
                "ORDER BY CASE WHEN status = 'rejected' THEN 0 ELSE 1 END, created_at",
                tuple(numbers),
            ).fetchall()
        return {row["order_number"]: dict(row) for row in rows}

    def all(self):
        with self.store.connect() as db:
            rows = db.execute("SELECT * FROM refunds ORDER BY created_at DESC")
            return [dict(row) for row in rows]
