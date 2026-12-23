"""Team page: ship orders, and approve or reject refund requests."""

import hmac
import os

import streamlit as st

import services
from database import order_id
from tools import rupees
from ui import REFUND_STATUS, status_badge

MAX_ATTEMPTS = 5


def sign_in():
    """Compare the password safely and limit the number of tries."""
    typed = st.session_state.team_password.encode()
    if hmac.compare_digest(typed, os.environ["TEAM_PASSWORD"].encode()):
        st.session_state.team_member = True
    else:
        st.session_state.wrong_passwords = st.session_state.get("wrong_passwords", 0) + 1


def sign_out():
    st.session_state.team_member = False


def decide(refund_id, approved):
    refund = services.approvals().decide(refund_id, approved)
    st.session_state.team_notice = (refund["status"], refund["note"])


def ship(number):
    if services.store().mark_shipped(number):
        st.toast(f"{order_id(number)} is marked as shipped.", icon=":material/local_shipping:")
    else:
        st.toast(f"{order_id(number)} was just cancelled or changed.", icon=":material/error:")


def show_order_to_ship(order):
    with st.container(border=True, horizontal=True, vertical_alignment="center"):
        with st.container(gap="xsmall"):
            st.markdown(f"**{order['id']}**, {rupees(order['total'])}")
            items = ", ".join(f"{item['quantity']} x {item['name']}" for item in order["items"])
            st.caption(f"{items}. Ordered on {order['ordered_on']}.")
        st.button(
            "Mark as shipped",
            key=f"ship_{order['number']}",
            icon=":material/local_shipping:",
            on_click=ship,
            args=(order["number"],),
        )


@st.dialog("Approve this refund?")
def confirm_approval(refund):
    st.markdown(
        f"This sends **{rupees(refund['amount'])}** back for "
        f"**{order_id(refund['order_number'])}**. It cannot be undone."
    )
    if st.button("Approve and send", type="primary", key="confirm_approval"):
        with st.spinner("Sending the refund..."):
            decide(refund["id"], True)
        st.rerun()


@st.dialog("Reset the demo data?")
def confirm_reset():
    st.markdown("This deletes all new orders and refund requests.")
    if st.button("Reset", type="primary", key="confirm_reset"):
        services.store().reset()
        st.session_state.pop("open_order", None)
        st.rerun()


def show_request(refund):
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(
                f"**{order_id(refund['order_number'])}**, {rupees(refund['amount'])}",
                width="content",
            )
            status_badge(REFUND_STATUS, refund["status"])
        # st.text, so a customer cannot add links or formatting to this page.
        st.text(refund["reason"])
        if refund["note"]:
            st.caption(refund["note"])
        with st.container(horizontal=True):
            st.button(
                "Approve" if refund["status"] == "waiting" else "Try again",
                key=f"approve_{refund['id']}",
                type="primary",
                icon=":material/check:",
                on_click=confirm_approval,
                args=(refund,),
            )
            # A refund with an unknown result may have been sent already.
            if refund["status"] != "unknown":
                st.button(
                    "Reject",
                    key=f"reject_{refund['id']}",
                    icon=":material/close:",
                    on_click=decide,
                    args=(refund["id"], False),
                )


st.title("Team")

if not os.getenv("TEAM_PASSWORD"):
    st.info(
        "Set TEAM_PASSWORD in the .env file and restart the app to use this page.",
        title="This page is locked",
        icon=":material/lock:",
    )
    st.stop()

if not st.session_state.get("team_member"):
    attempts = st.session_state.get("wrong_passwords", 0)
    if attempts >= MAX_ATTEMPTS:
        st.error("Too many wrong passwords.")
        st.stop()
    with st.form("sign_in", width=420):
        st.text_input("Team password", type="password", key="team_password")
        st.form_submit_button("Sign in", type="primary", on_click=sign_in)
    if attempts:
        st.error("That password is not right.")
    st.stop()

if notice := st.session_state.pop("team_notice", None):
    status, note = notice
    show = {"refunded": st.success, "rejected": st.info}.get(status, st.error)
    show(note or "The request was rejected.", title=REFUND_STATUS[status][0])

everything = services.refunds().all()
open_requests = [r for r in everything if r["status"] in ("waiting", "failed", "unknown")]
finished = [r for r in everything if r["status"] in ("refunded", "rejected")]
refunded = [r for r in finished if r["status"] == "refunded"]

# An order with an open refund request must be decided before it can be shipped.
in_refund = {refund["order_number"] for refund in open_requests}
to_ship = [o for o in services.store().orders_to_ship() if o["number"] not in in_refund]

with st.grid(4, min_column_width=200):
    st.metric("To decide", len(open_requests), border=True)
    st.metric("To ship", len(to_ship), border=True)
    st.metric("Refunded", len(refunded), border=True)
    st.metric("Amount refunded", rupees(sum(r["amount"] for r in refunded)), border=True)

st.subheader("Refunds to decide")
if not open_requests:
    st.caption("Nothing is waiting. New refund requests appear here.")
for request in open_requests:
    show_request(request)

st.subheader("Orders to ship")
if not to_ship:
    st.caption("Every paid order is shipped.")
for order in to_ship:
    show_order_to_ship(order)

if finished:
    st.subheader("Finished refunds")
    st.dataframe(
        [
            {
                "Order": order_id(refund["order_number"]),
                "Amount": rupees(refund["amount"]),
                "Result": REFUND_STATUS[refund["status"]][0],
                "Reason": refund["reason"],
                "Razorpay refund": refund["razorpay_refund_id"] or "None",
                "Note": refund["note"] or "",
            }
            for refund in finished
        ],
        hide_index=True,
        alt="Finished refund requests",
    )

ratings = services.feedback().all()
if ratings:
    st.subheader("Answer ratings")
    helpful = sum(rating["helpful"] for rating in ratings)
    st.caption(f"{helpful} of {len(ratings)} rated answers were helpful.")
    st.dataframe(
        [
            {
                "Helpful": "Yes" if rating["helpful"] else "No",
                "Question": rating["question"],
                "Answer": rating["answer"],
            }
            for rating in ratings
        ],
        hide_index=True,
        alt="Ratings that customers gave to the assistant's answers",
    )

with st.container(horizontal=True):
    st.button("Sign out", icon=":material/logout:", key="sign_out", on_click=sign_out)
    st.button(
        "Reset demo data",
        icon=":material/restart_alt:",
        type="tertiary",
        key="reset",
        on_click=confirm_reset,
    )
