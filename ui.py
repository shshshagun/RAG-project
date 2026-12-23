"""Small display helpers shared by the pages."""

import streamlit as st

import services
from errors import StoreError
from tools import receipt, rupees

ORDER_STATUS = {
    "awaiting_payment": ("Awaiting payment", ":material/schedule:", "orange"),
    "confirmed": ("Confirmed", ":material/check_circle:", "blue"),
    "shipped": ("Shipped", ":material/local_shipping:", "blue"),
    "delivered": ("Delivered", ":material/package_2:", "green"),
    "refunded": ("Refunded", ":material/undo:", "gray"),
}

REFUND_STATUS = {
    "waiting": ("Waiting for approval", ":material/schedule:", "orange"),
    "processing": ("Being sent", ":material/sync:", "blue"),
    "refunded": ("Refunded", ":material/check_circle:", "green"),
    "rejected": ("Rejected", ":material/close:", "gray"),
    "failed": ("Not sent", ":material/error:", "red"),
    "unknown": ("Result unknown", ":material/help:", "orange"),
}


def status_badge(statuses, status):
    label, icon, color = statuses[status]
    st.badge(label, icon=icon, color=color)


def show_receipt(order, key):
    """Show the proof of a finished refund, with a copy to keep."""
    refund = services.refunds().for_order(order["number"])
    proof = receipt(order, refund)
    if proof is None:
        return
    st.markdown("**Refund receipt**")
    st.table(proof, border="horizontal")
    st.caption(refund["note"])
    lines = ["ResolveAI refund receipt", ""]
    lines += [f"{name}: {value}" for name, value in proof.items()]
    st.download_button(
        "Download receipt",
        "\n".join([*lines, "", refund["note"], ""]),
        file_name=f"refund-{order['id']}.txt",
        icon=":material/download:",
        key=f"receipt_{key}",
        on_click="ignore",
    )


def show_payment(order, key):
    """Show the Pay button for an unpaid order. key keeps two of them apart on a page."""
    payments = services.payments()
    if payments.client is None:
        st.caption("Payments are switched off because no Razorpay test keys are set.")
        return
    try:
        with st.spinner("Getting your payment link..."):
            url = payments.payment_link(order)
    except StoreError as error:
        st.error(str(error))
        st.button("Try again", icon=":material/refresh:", key=f"retry_{key}")
        return
    with st.container(horizontal=True):
        st.link_button(
            f"Pay {rupees(order['total'])}",
            url,
            type="primary",
            icon=":material/credit_card:",
        )
        if st.button("I have paid", icon=":material/refresh:", key=f"refresh_{key}"):
            try:
                paid = payments.check(order)["status"] != "awaiting_payment"
            except StoreError as error:
                st.error(str(error))
                return
            if paid:
                st.rerun()
            st.toast("Razorpay has not confirmed the payment yet.", icon=":material/schedule:")
    st.caption("Test mode: no real money is taken.")
