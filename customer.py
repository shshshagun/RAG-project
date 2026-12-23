"""Who is using the app: a Google account, a demo customer or nobody yet."""

from dataclasses import dataclass

import streamlit as st

from demo_data import EXAMPLES


@dataclass(frozen=True)
class Customer:
    name: str
    email: str
    demo: bool = False


# Visitors can try the app as one of these made-up people, without an account.
DEMO_CUSTOMERS = {
    email: Customer(email.partition("@")[0].title(), email, demo=True)
    for _, email, _ in EXAMPLES
}


def google_is_ready():
    """Google sign-in needs its settings in .streamlit/secrets.toml."""
    try:
        return bool(st.secrets["auth"]["client_id"])
    except (KeyError, FileNotFoundError):
        return False


def google_account():
    """Return what Google says about the user. Streamlit has checked the signature."""
    return st.user.to_dict()


def current_customer():
    account = google_account()
    if account.get("is_logged_in"):
        if account.get("email_verified") is not True:
            return None
        return Customer(account.get("name") or "Customer", account["email"].lower())
    return DEMO_CUSTOMERS.get(st.session_state.get("demo_customer"))


def sign_in_as_demo(email):
    st.session_state.demo_customer = email


def sign_out():
    for name in ("demo_customer", "messages", "conversation_id", "open_order", "cart"):
        st.session_state.pop(name, None)
    if google_account().get("is_logged_in"):
        st.logout()


@st.dialog("Sign in")
def sign_in_dialog():
    st.button(
        "Continue with Google",
        type="primary",
        width="stretch",
        key="google",
        disabled=not google_is_ready(),
        on_click=st.login,
    )
    if not google_is_ready():
        st.caption("Google sign-in is not set up yet.")
    st.markdown("**Or try it as a demo customer**")
    notes = {email: f"{DEMO_CUSTOMERS[email].name}: {note}" for _, email, note in EXAMPLES}
    email = st.selectbox(
        "Demo customer", list(notes), format_func=notes.get, key="demo_choice"
    )
    if st.button("Continue as demo customer", width="stretch", key="use_demo"):
        sign_in_as_demo(email)
        st.rerun()


def sign_in_button(place):
    st.button(
        "Sign in", icon=":material/login:", key=f"sign_in_{place}", on_click=sign_in_dialog
    )


def show_account():
    """Show who is signed in, in the sidebar of every page."""
    customer = current_customer()
    with st.sidebar:
        if customer is None:
            sign_in_button("sidebar")
            return
        st.text(customer.name)
        st.caption("Demo customer" if customer.demo else "Signed in with Google")
        st.button("Sign out", icon=":material/logout:", key="customer_sign_out", on_click=sign_out)
