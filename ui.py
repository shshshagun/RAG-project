"""Small display helpers shared by the pages."""

import streamlit as st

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
