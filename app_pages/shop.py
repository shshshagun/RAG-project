"""Browse the made-up store and place a mock order."""

import streamlit as st

import services
from customer import current_customer, sign_in_button
from database import FREE_SHIPPING_ABOVE, shipping_for
from tools import rupees

MAX_PER_PRODUCT = 5

cart = st.session_state.setdefault("cart", {})
products = {product["id"]: product for product in services.store().products()}


def change(product_id, amount):
    count = min(cart.get(product_id, 0) + amount, MAX_PER_PRODUCT)
    if count > 0:
        cart[product_id] = count
    else:
        cart.pop(product_id, None)


def amount_buttons(product_id, place):
    """Show minus, count and plus for a product that is in the cart."""
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.button(
            "",
            key=f"{place}_less_{product_id}",
            icon=":material/remove:",
            on_click=change,
            args=(product_id, -1),
        )
        st.markdown(f"**{cart[product_id]}**", width="content")
        st.button(
            "",
            key=f"{place}_more_{product_id}",
            icon=":material/add:",
            disabled=cart[product_id] >= MAX_PER_PRODUCT,
            on_click=change,
            args=(product_id, 1),
        )


@st.dialog("Your cart", position="right")
def show_cart():
    if not cart:
        st.markdown("Your cart is empty.")
        return
    for product_id in list(cart):
        product = products[product_id]
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"{product['name']}  \n:gray[{rupees(product['price'])} each]")
            amount_buttons(product_id, "cart")

    items_total = sum(products[item]["price"] * count for item, count in cart.items())
    shipping = shipping_for(items_total)
    st.table(
        {
            "Items": rupees(items_total),
            "Shipping": rupees(shipping) if shipping else "Free",
            "Total": rupees(items_total + shipping),
        },
        border="horizontal",
    )
    customer = current_customer()
    if customer is None:
        st.caption("Close the cart and sign in to place your order.")
        return
    st.caption(f"This is a demo store. The order is saved for {customer.name}.")
    if st.button("Place order", type="primary", width="stretch", key="place_order"):
        order = services.store().create_order(customer.name, customer.email, cart)
        cart.clear()
        st.session_state.open_order = order["id"]
        st.switch_page("app_pages/orders.py")


with st.container(horizontal=True, vertical_alignment="bottom"):
    st.title("Shop")
    count = sum(cart.values())
    st.button(
        f"Cart ({count})",
        icon=":material/shopping_cart:",
        type="primary" if count else "secondary",
        key="open_cart",
        on_click=show_cart,
    )
st.caption(
    f"Mock products, paid in Razorpay test mode. "
    f"Free shipping above {rupees(FREE_SHIPPING_ABOVE)}."
)

if cart and current_customer() is None:
    with st.container(horizontal=True, vertical_alignment="center"):
        st.markdown("Sign in to place your order.", width="content")
        sign_in_button("shop")

categories = sorted({product["category"] for product in products.values()})
chosen = st.pills("Category", categories, selection_mode="multi", key="categories")

with st.grid("auto", min_column_width=210):
    for product_id, product in products.items():
        if chosen and product["category"] not in chosen:
            continue
        with st.container(border=True, height="stretch"):
            st.markdown(f"## :primary[:material/{product['icon']}:]")
            st.markdown(f"**{product['name']}**  \n:gray[{product['description']}]")
            if not product["returnable"]:
                st.caption(":material/block: Cannot be returned")
            st.space("stretch")
            st.markdown(f"**{rupees(product['price'])}**")
            if product_id in cart:
                amount_buttons(product_id, "shop")
            else:
                st.button(
                    "Add to cart",
                    key=f"add_{product_id}",
                    icon=":material/add_shopping_cart:",
                    width="stretch",
                    on_click=change,
                    args=(product_id, 1),
                )
