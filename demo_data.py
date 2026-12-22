"""Made-up products, customers and orders. No real people or purchases."""

from datetime import timedelta

# id, name, category, price in paise, description, icon, returnable
PRODUCTS = [
    (1, "Wireless headphones", "Electronics", 1999_00, "Over-ear, 30 hour battery", "headphones", 1),
    (2, "Smart watch", "Electronics", 2499_00, "Heart rate and step tracking", "watch", 1),
    (3, "Bluetooth speaker", "Electronics", 1299_00, "Splash proof and pocket sized", "speaker", 1),
    (4, "Running shoes", "Footwear", 1799_00, "Light, cushioned everyday pair", "steps", 1),
    (5, "Cotton T-shirt", "Clothing", 399_00, "Soft, regular fit", "apparel", 1),
    (6, "Laptop backpack", "Bags", 1149_00, "Fits a 15 inch laptop", "backpack", 1),
    (7, "Desk lamp", "Home", 699_00, "Three brightness levels", "desk", 1),
    (8, "Cotton socks (3 pairs)", "Innerwear", 249_00, "Breathable ankle socks", "laundry", 0),
    (9, "Dark chocolate box", "Grocery", 349_00, "12 pieces, 70% cocoa", "cookie", 0),
    (10, "Gift card", "Gift cards", 500_00, "Sent by email, valid 12 months", "redeem", 0),
]

NAMES = [
    "Aarav", "Diya", "Kabir", "Meera", "Rohan", "Isha", "Arjun", "Nisha", "Vikram", "Tara",
    "Neel", "Pooja", "Karan", "Riya", "Sameer", "Anika", "Dev", "Kavya", "Manav", "Leela",
]

CUSTOMERS = [
    (number, name, f"{name.lower()}@example.com")
    for number, name in enumerate(NAMES, start=1)
]

STATUSES = ["delivered", "shipped", "confirmed", "awaiting_payment", "delivered", "refunded"]


def demo_orders(today):
    """Return 30 orders dated relative to today, so the examples never expire.

    Each one is: customer, status, ordered on, delivered on, {product: quantity}.
    """

    def ago(days):
        return today - timedelta(days=days)

    orders = [
        (1, "delivered", ago(8), ago(3), {1: 1}),  # ORD-1001: can be returned
        (2, "delivered", ago(26), ago(20), {4: 1}),  # ORD-1002: too late to return
        (3, "shipped", ago(3), None, {6: 1, 5: 1}),  # ORD-1003: can be cancelled
        (4, "awaiting_payment", ago(1), None, {7: 1}),  # ORD-1004: not paid
        (5, "delivered", ago(7), ago(2), {8: 2}),  # ORD-1005: cannot be returned
        (6, "refunded", ago(15), ago(10), {3: 1}),  # ORD-1006: already refunded
    ]
    for number in range(7, 31):
        status = STATUSES[number % len(STATUSES)]
        delivered = ago(number % 12 + 1) if status in ("delivered", "refunded") else None
        ordered = ago(number % 12 + 6) if delivered else ago(number % 4)
        items = {number % 10 + 1: 1, (number * 3) % 10 + 1: number % 2 + 1}
        orders.append(((number - 1) % 20 + 1, status, ordered, delivered, items))
    return orders


# Shown in the app so visitors know what to try.
EXAMPLES = [
    ("ORD-1001", "aarav@example.com", "Delivered 3 days ago, can be returned"),
    ("ORD-1002", "diya@example.com", "Delivered 20 days ago, too late to return"),
    ("ORD-1003", "kabir@example.com", "On its way, can be cancelled"),
    ("ORD-1004", "meera@example.com", "Not paid yet"),
    ("ORD-1005", "rohan@example.com", "Innerwear, cannot be returned"),
    ("ORD-1006", "isha@example.com", "Already refunded"),
]
