"""Cart rules, shared by the Shop page and the shop agent.

A cart is a dictionary of {product ID: quantity} in the visitor's own session.
"""

from database import shipping_for

MAX_PER_PRODUCT = 5


def change(cart, product_id, amount):
    """Add or remove some of a product, between 0 and the limit."""
    count = min(cart.get(product_id, 0) + amount, MAX_PER_PRODUCT)
    if count > 0:
        cart[product_id] = count
    else:
        cart.pop(product_id, None)


def cart_total(cart, products):
    """Return the items total and the shipping. Prices come from the database."""
    prices = {product["id"]: product["price"] for product in products}
    items_total = sum(prices[item] * count for item, count in cart.items())
    return items_total, shipping_for(items_total)
