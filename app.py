"""ResolveAI. Run with: streamlit run app.py"""

import streamlit as st
from dotenv import load_dotenv

import services
from customer import show_account
from errors import StoreError

load_dotenv()

st.set_page_config(page_icon=":material/support_agent:")
st.logo("assets/logo.svg", size="large")

page = st.navigation(
    [
        st.Page(
            "app_pages/chat.py",
            title="Chat",
            icon=":material/chat:",
            help="Ask the assistant about store policies, an order or a refund.",
        ),
        st.Page(
            "app_pages/shop.py",
            title="Shop",
            icon=":material/storefront:",
            help="Browse the made-up products and place a mock order.",
        ),
        st.Page(
            "app_pages/orders.py",
            title="Your orders",
            icon=":material/package_2:",
            help="Track an order, pay for it in test mode or ask for a refund.",
        ),
        st.Page(
            "app_pages/results.py",
            title="Results",
            icon=":material/monitoring:",
            help="See how the assistant scored on its test questions.",
        ),
        st.Page(
            "app_pages/team.py",
            title="Team",
            icon=":material/shield_person:",
            help="For the store team: ship orders and decide on refund requests.",
        ),
    ],
    position="top",
)

try:
    services.razorpay_client()
    services.store().refresh_demo_dates()
except StoreError as error:
    st.error(str(error), title="ResolveAI cannot start", icon=":material/lock:")
    st.stop()

show_account()
page.run()
