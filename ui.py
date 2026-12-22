"""Small display helpers shared by the pages."""

import streamlit as st

ORDER_STATUS = {
    "awaiting_payment": ("Awaiting payment", ":material/schedule:", "orange"),
    "confirmed": ("Confirmed", ":material/check_circle:", "blue"),
    "shipped": ("Shipped", ":material/local_shipping:", "blue"),
    "delivered": ("Delivered", ":material/package_2:", "green"),
    "refunded": ("Refunded", ":material/undo:", "gray"),
}


def status_badge(statuses, status):
    label, icon, color = statuses[status]
    st.badge(label, icon=icon, color=color)
