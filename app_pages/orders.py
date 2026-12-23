"""Look up an order, pay for it or ask for a refund."""

import streamlit as st

import services
from customer import DEMO_CUSTOMERS, current_customer, sign_in_as_demo, sign_in_button
from errors import StoreError
from refunds import refund_problem
from tools import rupees
from ui import ORDER_STATUS, REFUND_STATUS, status_badge

STAGES = ["awaiting_payment", "confirmed", "shipped", "delivered"]


def open_order(order_id):
    st.session_state.open_order = order_id


def close_order():
    st.session_state.pop("open_order", None)


@st.dialog("Ask for a refund")
def ask_for_refund(order):
    st.markdown(f"**{order['id']}**, {rupees(order['total'])}")
    reason = st.text_area("Why do you want a refund?", max_chars=300)
    st.caption("A team member checks every request before any money is sent.")
    if st.button("Send request", type="primary", key="send_refund_request"):
        if not reason.strip():
            st.error("Please give a short reason.")
            return
        try:
            refund = services.refunds().draft(order, reason.strip())
        except StoreError as error:
            st.error(str(error))
            return
        services.approvals().start(refund["id"])
        st.rerun()


def show_progress(order):
    """Show the four stages of an order, with the finished ones ticked."""
    if order["status"] == "refunded":
        return
    reached = STAGES.index(order["status"])
    with st.grid(4, min_column_width=130):
        for number, stage in enumerate(STAGES):
            label = "Order placed" if number == 0 else ORDER_STATUS[stage][0]
            icon = "check_circle" if number <= reached else "radio_button_unchecked"
            color = "green" if number <= reached else "gray"
            st.markdown(f":{color}[:material/{icon}: {label}]")


def show_payment(order):
    payments = services.payments()
    if payments.client is None:
        st.caption("Payments are switched off because no Razorpay test keys are set.")
        return
    try:
        with st.spinner("Getting your payment link..."):
            url = payments.payment_link(order)
    except StoreError as error:
        st.error(str(error))
        st.button("Try again", icon=":material/refresh:", key="retry_payment")
        return
    with st.container(horizontal=True):
        st.link_button(
            f"Pay {rupees(order['total'])}",
            url,
            type="primary",
            icon=":material/credit_card:",
        )
        if st.button("I have paid", icon=":material/refresh:", key="refresh_payment"):
            try:
                paid = payments.check(order)["status"] != "awaiting_payment"
            except StoreError as error:
                st.error(str(error))
                return
            if paid:
                st.rerun()
            st.toast("Razorpay has not confirmed the payment yet.", icon=":material/schedule:")
    st.caption("Test mode: no real money is taken.")


def show_refund(order):
    refund = services.refunds().for_order(order["number"])
    if refund:
        with st.container(border=True):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown("**Refund request**", width="content")
                status_badge(REFUND_STATUS, refund["status"])
            st.caption(f"{rupees(refund['amount'])}: {refund['reason']}")
    if refund is None or refund["status"] == "rejected":
        problem = refund_problem(order, services.refunds().today())
        st.button(
            "Ask for a refund",
            icon=":material/undo:",
            key="ask_refund",
            disabled=problem is not None,
            on_click=ask_for_refund,
            args=(order,),
        )
        if problem:
            st.caption(problem)


def show_order(order):
    with st.container(border=True, gap="medium"):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.subheader(order["id"], width="content")
            status_badge(ORDER_STATUS, order["status"])
        show_progress(order)
        rows = {
            f"{item['quantity']} x {item['name']}": rupees(item["price"] * item["quantity"])
            for item in order["items"]
        }
        rows["Shipping"] = rupees(order["shipping"]) if order["shipping"] else "Free"
        rows["Total"] = rupees(order["total"])
        st.table(rows, border="horizontal")
        dates = f"Ordered on {order['ordered_on']}"
        if order["delivered_on"]:
            dates += f", delivered on {order['delivered_on']}"
        st.caption(dates)
        if order["status"] == "awaiting_payment":
            show_payment(order)
        else:
            show_refund(order)


def welcome_back():
    """Open the order of a customer whom Razorpay sent back after paying."""
    try:
        order = services.payments().returned(st.query_params.to_dict())
    except StoreError as error:
        st.error(str(error))
        return
    st.query_params.clear()
    if order is None:
        st.error("We could not match that payment. Open your order to check it.")
        return
    # Razorpay opens a new tab, which does not know the demo customer yet.
    if current_customer() is None and order["email"] in DEMO_CUSTOMERS:
        sign_in_as_demo(order["email"])
        st.session_state.payment_notice = order["status"]
        open_order(order["id"])
        st.rerun()
    open_order(order["id"])
    show_payment_notice(order["status"])


def show_payment_notice(status):
    if status == "awaiting_payment":
        st.info("Razorpay has not confirmed the payment yet. Press I have paid in a moment.")
    else:
        st.success("Payment received. Thank you!", icon=":material/check_circle:")


st.title("Your orders")

if "razorpay_payment_link_id" in st.query_params:
    welcome_back()
if "payment_notice" in st.session_state:
    show_payment_notice(st.session_state.pop("payment_notice"))

customer = current_customer()
if customer is None:
    st.markdown("Sign in to see your orders, pay for them or ask for a refund.")
    sign_in_button("orders")
    st.stop()

found = None
if "open_order" in st.session_state:
    found = services.store().order_for_customer(st.session_state.open_order, customer.email)

if found:
    st.button(
        "All orders",
        icon=":material/arrow_back:",
        type="tertiary",
        key="back",
        on_click=close_order,
    )
    show_order(found)
else:
    orders = services.store().orders_of(customer.email)
    if not orders:
        st.markdown("You have no orders yet.")
        st.page_link("app_pages/shop.py", label="Go to the shop", icon=":material/storefront:")
    with st.grid("auto", min_column_width=220):
        for order in orders:
            with st.container(border=True, height="stretch"):
                st.markdown(f"**{order['id']}**")
                status_badge(ORDER_STATUS, order["status"])
                st.caption(", ".join(item["name"] for item in order["items"]))
                st.space("stretch")
                st.markdown(f"**{rupees(order['total'])}**")
                st.button(
                    "Open",
                    key=f"open_{order['id']}",
                    width="stretch",
                    on_click=open_order,
                    args=(order["id"],),
                )
