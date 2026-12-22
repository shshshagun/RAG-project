"""ResolveAI. Run with: streamlit run app.py"""

import streamlit as st
from dotenv import load_dotenv

import services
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
    ],
    position="top",
)

try:
    services.razorpay_client()
except StoreError as error:
    st.error(str(error), title="ResolveAI cannot start", icon=":material/lock:")
    st.stop()

page.run()
