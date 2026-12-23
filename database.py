"""The store's SQLite database: products, customers, orders and refunds.

Money is stored in paise (Rs 1 = 100 paise), which is what Razorpay expects.
"""

import sqlite3
from contextlib import contextmanager
from datetime import date

from demo_data import CUSTOMERS, PRODUCTS, demo_orders

FREE_SHIPPING_ABOVE = 499_00
SHIPPING_CHARGE = 49_00
FIRST_ORDER = 1001

# Raise this when the tables change. Older demo databases are then rebuilt.
SCHEMA_VERSION = 3

SCHEMA = """
DROP TABLE IF EXISTS refunds;
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS customers;
DROP TABLE IF EXISTS products;
CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price INTEGER NOT NULL CHECK (price > 0),
    description TEXT NOT NULL,
    icon TEXT NOT NULL,
    returnable INTEGER NOT NULL
);
CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE
);
CREATE TABLE orders (
    number INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers (id),
    status TEXT NOT NULL CHECK (
        status IN ('awaiting_payment', 'confirmed', 'shipped', 'delivered', 'refunded')
    ),
    ordered_on TEXT NOT NULL,
    delivered_on TEXT,
    shipping INTEGER NOT NULL,
    total INTEGER NOT NULL CHECK (total > 0),
    demo_payment INTEGER NOT NULL DEFAULT 0,  -- 1: made-up order, never paid for real
    payment_link_id TEXT,
    payment_link_url TEXT,
    payment_id TEXT UNIQUE
);
CREATE TABLE order_items (
    order_number INTEGER NOT NULL REFERENCES orders (number),
    product_id INTEGER NOT NULL REFERENCES products (id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    price INTEGER NOT NULL
);
CREATE TABLE refunds (
    id TEXT PRIMARY KEY,  -- Also sent to Razorpay, so a retry cannot refund twice
    order_number INTEGER NOT NULL REFERENCES orders (number),
    amount INTEGER NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('waiting', 'processing', 'refunded', 'rejected', 'failed', 'unknown')
    ),
    razorpay_refund_id TEXT,
    note TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT
);
-- The database itself allows only one open or finished refund per order.
CREATE UNIQUE INDEX one_refund_per_order ON refunds (order_number)
    WHERE status != 'rejected';
"""


def order_id(number):
    return f"ORD-{number}"


def order_number(text):
    """Accept 'ORD-1001', 'ord 1001' or '1001'. Return None for anything else."""
    digits = str(text).upper().replace("ORD", "").strip(" -#")
    return int(digits) if digits.isascii() and digits.isdigit() else None


def shipping_for(items_total):
    return 0 if items_total > FREE_SHIPPING_ABOVE else SHIPPING_CHARGE


class Store:
    def __init__(self, path="store.db", today=None):
        self.path = str(path)
        with self.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
        if version != SCHEMA_VERSION:
            self.reset(today)

    @contextmanager
    def connect(self):
        """Open a connection, save the changes on success and always close it."""
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def products(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM products")]

    def create_order(self, name, email, quantities, today=None):
        """Create an unpaid order. Prices come from the database, not the caller."""
        quantities = {item: count for item, count in quantities.items() if count > 0}
        if not quantities:
            raise ValueError("Choose at least one product.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO customers (name, email) VALUES (?, ?) "
                "ON CONFLICT (email) DO NOTHING",
                (name.strip(), email.strip().lower()),
            )
            customer = db.execute(
                "SELECT id FROM customers WHERE email = ?", (email.strip().lower(),)
            ).fetchone()
            number = self._insert_order(
                db,
                customer["id"],
                "awaiting_payment",
                today or date.today(),
                None,
                quantities,
            )
        return self.order(number)

    def order(self, number):
        """Return one order with its items and customer, or None."""
        with self.connect() as db:
            row = db.execute(
                "SELECT orders.*, customers.name AS customer, customers.email "
                "FROM orders JOIN customers ON customers.id = orders.customer_id "
                "WHERE number = ?",
                (number,),
            ).fetchone()
            if row is None:
                return None
            items = db.execute(
                "SELECT products.name, products.returnable, quantity, order_items.price "
                "FROM order_items JOIN products ON products.id = product_id "
                "WHERE order_number = ?",
                (number,),
            ).fetchall()
        return {
            **dict(row),
            "id": order_id(number),
            "items": [dict(item) for item in items],
        }

    def order_for_customer(self, order, email):
        """Return the order only when the order ID and the email belong together."""
        number = order_number(order)
        found = self.order(number) if number is not None else None
        if found and found["email"] == str(email).strip().lower():
            return found
        return None

    def orders_of(self, email):
        """Return all orders of one customer, newest first."""
        with self.connect() as db:
            rows = db.execute(
                "SELECT number FROM orders JOIN customers ON customers.id = customer_id "
                "WHERE email = ? ORDER BY number DESC",
                (email.strip().lower(),),
            ).fetchall()
        return [self.order(row["number"]) for row in rows]

    def order_for_link(self, link_id):
        """Return the order that a payment link belongs to, or None."""
        with self.connect() as db:
            row = db.execute(
                "SELECT number FROM orders WHERE payment_link_id = ?", (link_id,)
            ).fetchone()
        return self.order(row["number"]) if row else None

    def save_payment_link(self, number, link_id, url):
        """Keep the first link if two were created at the same moment."""
        with self.connect() as db:
            db.execute(
                "UPDATE orders SET payment_link_id = ?, payment_link_url = ? "
                "WHERE number = ? AND payment_link_id IS NULL",
                (link_id, url, number),
            )
        return self.order(number)["payment_link_url"]

    def clear_payment_link(self, number, link_id):
        """Forget a link that can no longer be paid, so a new one can be made."""
        with self.connect() as db:
            db.execute(
                "UPDATE orders SET payment_link_id = NULL, payment_link_url = NULL "
                "WHERE number = ? AND payment_link_id = ?",
                (number, link_id),
            )

    def mark_paid(self, number, payment_id):
        with self.connect() as db:
            db.execute(
                "UPDATE orders SET status = 'confirmed', payment_id = ? "
                "WHERE number = ? AND status = 'awaiting_payment'",
                (payment_id, number),
            )

    def refresh_demo_dates(self, today=None):
        """Move the demo orders forward, so "delivered 3 days ago" stays true."""
        delivered = date.fromisoformat(self.order(FIRST_ORDER)["delivered_on"])
        days = ((today or date.today()) - delivered).days - 3
        if days <= 0:
            return
        with self.connect() as db:
            db.execute(
                "UPDATE orders SET ordered_on = date(ordered_on, :move), "
                "delivered_on = date(delivered_on, :move) "
                # The last condition stops two visitors moving the dates twice.
                "WHERE number < :first + 30 AND (SELECT delivered_on FROM orders "
                "WHERE number = :first) = :delivered",
                {
                    "move": f"+{days} days",
                    "first": FIRST_ORDER,
                    "delivered": delivered.isoformat(),
                },
            )

    def reset(self, today=None):
        """Delete everything and put the demo data back."""
        with self.connect() as db:
            db.executescript(SCHEMA)
            db.executemany(
                "INSERT INTO products "
                "(id, name, category, price, description, icon, returnable) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                PRODUCTS,
            )
            db.executemany(
                "INSERT INTO customers (id, name, email) VALUES (?, ?, ?)", CUSTOMERS
            )
            db.execute("DELETE FROM sqlite_sequence")
            db.execute(
                "INSERT INTO sqlite_sequence (name, seq) VALUES ('orders', ?)",
                (FIRST_ORDER - 1,),
            )
            for order in demo_orders(today or date.today()):
                self._insert_order(db, *order)
            db.execute(
                "UPDATE orders SET demo_payment = 1 WHERE status != 'awaiting_payment'"
            )
            db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def _insert_order(self, db, customer_id, status, ordered_on, delivered_on, items):
        prices = {row["id"]: row["price"] for row in db.execute("SELECT * FROM products")}
        items_total = sum(prices[item] * count for item, count in items.items())
        shipping = shipping_for(items_total)
        number = db.execute(
            "INSERT INTO orders "
            "(customer_id, status, ordered_on, delivered_on, shipping, total) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                customer_id,
                status,
                ordered_on.isoformat(),
                delivered_on.isoformat() if delivered_on else None,
                shipping,
                items_total + shipping,
            ),
        ).lastrowid
        db.executemany(
            "INSERT INTO order_items VALUES (?, ?, ?, ?)",
            [(number, item, count, prices[item]) for item, count in items.items()],
        )
        return number
