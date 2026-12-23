"""Look up an order, pay for it or ask for a refund."""

import streamlit as st

import services
from demo_data import EXAMPLES
from errors import StoreError
from refunds import refund_problem
from tools import NOT_FOUND, rupees
from ui import ORDER_STATUS, REFUND_STATUS, status_badge

STAGES = ["awaiting_payment", "confirmed", "shipped", "delivered"]


def open_order(order_id, email):
    st.session_state.open_order = (order_id, email)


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
        st.error("We could not match that payment. Look up your order to check it.")
        return
    open_order(order["id"], order["email"])
    if order["status"] == "awaiting_payment":
        st.info("Razorpay has not confirmed the payment yet. Press I have paid in a moment.")
    else:
        st.success("Payment received. Thank you!", icon=":material/check_circle:")


st.title("Your order")

if "razorpay_payment_link_id" in st.query_params:
    welcome_back()

if "open_order" in st.session_state:
    found = services.store().order_for_customer(*st.session_state.open_order)
    st.button(
        "Look up another order",
        icon=":material/arrow_back:",
        type="tertiary",
        key="back",
        on_click=close_order,
    )
    if found:
        show_order(found)
    else:
        st.error(NOT_FOUND)
else:
    st.caption("Enter the order ID and the email address used for the order.")
    with st.form("lookup"):
        order_id = st.text_input("Order ID", placeholder="ORD-1001", max_chars=20)
        email = st.text_input("Email", placeholder="aarav@example.com", max_chars=100)
        if st.form_submit_button("Find order", type="primary"):
            open_order(order_id, email)
            st.rerun()
    st.subheader("Or open a demo order")
    with st.grid("auto", min_column_width=220):
        for example, example_email, note in EXAMPLES:
            with st.container(border=True, height="stretch"):
                st.markdown(f"**{example}**")
                st.caption(note)
                st.space("stretch")
                st.button(
                    "Open",
                    key=f"open_{example}",
                    width="stretch",
                    on_click=open_order,
                    args=(example, example_email),
                )
