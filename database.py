"""The store's database: products, customers, orders and refunds.

Money is stored in paise (Rs 1 = 100 paise), which is what Razorpay expects.
"""

from datetime import date, datetime, timedelta, timezone

from connections import open_database
from demo_data import CUSTOMERS, PRODUCTS, demo_orders

FREE_SHIPPING_ABOVE = 499_00
SHIPPING_CHARGE = 49_00
FIRST_ORDER = 1001
DEMO_ORDERS = 30

# Raise this when the tables change. Older databases are then rebuilt, which deletes
# their orders. That is fine for a demo, but a real store would need migrations.
SCHEMA_VERSION = 3

# Columns that were added later. Older databases get them without losing their orders.
NEW_ORDER_COLUMNS = ("placed_at", "shipped_at")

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
    id {auto_id},
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE
);
CREATE TABLE orders (
    number {auto_id},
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
    payment_id TEXT UNIQUE,
    placed_at TEXT,  -- Exact time in UTC. Empty for the made-up orders.
    shipped_at TEXT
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


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def order_id(number):
    return f"ORD-{number}"


def order_number(text):
    """Accept 'ORD-1001', 'ord 1001' or '1001'. Return None for anything else."""
    digits = str(text).upper().replace("ORD", "").strip(" -#")
    return int(digits) if digits.isascii() and digits.isdigit() else None


def shipping_for(items_total):
    return 0 if items_total > FREE_SHIPPING_ABOVE else SHIPPING_CHARGE


class Store:
    def __init__(self, target="store.db", today=None):
        self.database = open_database(target)
        self.connect = self.database.connect
        if self.database.version() != SCHEMA_VERSION:
            self.reset(today)
        self._add_new_columns()

    def _add_new_columns(self):
        with self.connect() as db:
            for column in set(NEW_ORDER_COLUMNS) - self.database.columns(db, "orders"):
                db.execute(f"ALTER TABLE orders ADD COLUMN {column} TEXT")

    def products(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM products ORDER BY id")]

    def create_order(self, name, email, quantities, today=None):
        """Create an unpaid order. Prices come from the database, not the caller."""
        quantities = {item: count for item, count in quantities.items() if count > 0}
        if not quantities:
            raise ValueError("Choose at least one product.")
        with self.connect() as db:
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
            db.execute("UPDATE orders SET placed_at = ? WHERE number = ?", (now(), number))
        return self.order(number)

    def order(self, number):
        """Return one order with its items and customer, or None."""
        found = self._orders("orders.number = ?", number)
        return found[0] if found else None

    def _orders(self, condition, value):
        """Return the matching orders, newest first. Two queries, however many match."""
        tables = "orders JOIN customers ON customers.id = orders.customer_id"
        with self.connect() as db:
            rows = db.execute(
                "SELECT orders.*, customers.name AS customer, customers.email "
                f"FROM {tables} WHERE {condition} ORDER BY orders.number DESC",
                (value,),
            ).fetchall()
            items = db.execute(
                "SELECT order_number, products.name, products.returnable, quantity, "
                "order_items.price "
                "FROM order_items JOIN products ON products.id = product_id "
                f"WHERE order_number IN (SELECT orders.number FROM {tables} "
                f"WHERE {condition}) ORDER BY products.id",
                (value,),
            ).fetchall()
        return [
            {
                **dict(row),
                "id": order_id(row["number"]),
                "items": [
                    {name: item[name] for name in ("name", "returnable", "quantity", "price")}
                    for item in items
                    if item["order_number"] == row["number"]
                ],
            }
            for row in rows
        ]

    def order_for_customer(self, order, email):
        """Return the order only when the order ID and the email belong together."""
        number = order_number(order)
        found = self.order(number) if number is not None else None
        if found and found["email"] == str(email).strip().lower():
            return found
        return None

    def orders_of(self, email):
        """Return all orders of one customer, newest first."""
        return self._orders("customers.email = ?", email.strip().lower())

    def order_for_link(self, link_id):
        """Return the order that a payment link belongs to, or None."""
        found = self._orders("orders.payment_link_id = ?", link_id)
        return found[0] if found else None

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

    def orders_to_ship(self):
        """Return the paid orders that nobody has shipped yet, newest first."""
        return self._orders("orders.status = ?", "confirmed")

    def mark_shipped(self, number):
        """Ship a paid order, unless it is being refunded. Return whether it worked."""
        with self.connect() as db:
            self.lock_order(db, number, "confirmed")
            changed = db.execute(
                "UPDATE orders SET status = 'shipped', shipped_at = ? "
                "WHERE number = ? AND status = 'confirmed' AND NOT EXISTS ("
                "SELECT 1 FROM refunds WHERE order_number = ? AND status != 'rejected')",
                (now(), number, number),
            )
            return changed.rowcount == 1

    def lock_order(self, db, number, status):
        """Make others wait until our changes are saved, so that an order cannot be
        shipped and refunded at the same moment. Return False if the status changed."""
        locked = db.execute(
            "UPDATE orders SET status = status WHERE number = ? AND status = ?",
            (number, status),
        )
        return locked.rowcount == 1

    def refresh_demo_dates(self, today=None):
        """Move the demo orders forward, so "delivered 3 days ago" stays true."""
        with self.connect() as db:
            orders = db.execute(
                "SELECT number, ordered_on, delivered_on FROM orders WHERE number < ? "
                "ORDER BY number",
                (FIRST_ORDER + DEMO_ORDERS,),
            ).fetchall()
            delivered = date.fromisoformat(orders[0]["delivered_on"])
            days = ((today or date.today()) - delivered).days - 3
            if days <= 0:
                return

            def moved(day):
                return (date.fromisoformat(day) + timedelta(days)).isoformat() if day else None

            # The new dates are worked out here, so two visitors at once save the same ones.
            db.executemany(
                "UPDATE orders SET ordered_on = ?, delivered_on = ? WHERE number = ?",
                [
                    (moved(row["ordered_on"]), moved(row["delivered_on"]), row["number"])
                    for row in orders
                ],
            )

    def reset(self, today=None):
        """Delete everything and put the demo data back."""
        with self.connect() as db:
            self.database.create_tables(db, SCHEMA, SCHEMA_VERSION, FIRST_ORDER)
            db.executemany(
                "INSERT INTO products "
                "(id, name, category, price, description, icon, returnable) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                PRODUCTS,
            )
            db.executemany(
                "INSERT INTO customers (id, name, email) VALUES (?, ?, ?)", CUSTOMERS
            )
            for order in demo_orders(today or date.today()):
                self._insert_order(db, *order)
            db.execute(
                "UPDATE orders SET demo_payment = 1 WHERE status != 'awaiting_payment'"
            )

    def _insert_order(self, db, customer_id, status, ordered_on, delivered_on, items):
        prices = {row["id"]: row["price"] for row in db.execute("SELECT * FROM products")}
        items_total = sum(prices[item] * count for item, count in items.items())
        shipping = shipping_for(items_total)
        number = db.execute(
            "INSERT INTO orders "
            "(customer_id, status, ordered_on, delivered_on, shipping, total) "
            "VALUES (?, ?, ?, ?, ?, ?) RETURNING number",
            (
                customer_id,
                status,
                ordered_on.isoformat(),
                delivered_on.isoformat() if delivered_on else None,
                shipping,
                items_total + shipping,
            ),
        ).fetchall()[0]["number"]
        db.executemany(
            "INSERT INTO order_items VALUES (?, ?, ?, ?)",
            [(number, item, count, prices[item]) for item, count in items.items()],
        )
        return number
