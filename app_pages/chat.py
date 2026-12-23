"""Chat with the support agents."""

import os
import uuid

import streamlit as st

import services
from customer import current_customer
from guardrails import MAX_MESSAGE_LENGTH
from ui import ORDER_STATUS

SUGGESTIONS = {
    ":material/undo: Return an item": "How long do I have to return an item?",
    ":material/local_shipping: Shipping cost": "How much does shipping cost?",
    ":material/credit_card: Ways to pay": "Which payment methods do you accept?",
    ":material/package_2: Broken on arrival": "What if my item arrives damaged?",
}


def new_chat():
    st.session_state.messages = []
    st.session_state.conversation_id = uuid.uuid4().hex


def ask_about(order, request):
    st.session_state.next_question = f"{request} {order}."


def show_reply(reply):
    if reply["steps"]:
        with st.status("How I worked this out", type="compact", state="complete"):
            for step in reply["steps"]:
                st.markdown(f":material/check: {step}")
    st.markdown(reply["text"])
    if reply["sources"]:
        with st.expander("Sources", icon=":material/menu_book:"):
            for source in reply["sources"]:
                # Leave out the first line, which repeats the headings.
                text = source["text"].partition("\n")[2]
                st.markdown(f"**[{source['number']}] {source['section']}**")
                st.caption(f"{source['file']}\n\n{text}")


def get_reply(question):
    with st.status(":shimmer[Reading your message]", type="compact") as status:

        def on_step(step):
            st.markdown(f":material/check: {step}")
            status.update(label=f":shimmer[{step}]")

        try:
            return services.support_graph().ask(
                question,
                st.session_state.conversation_id,
                customer.email if customer else None,
                on_step,
            )
        except Exception as error:
            text = (
                f"The assistant could not be reached ({type(error).__name__}). "
                "Please try again in a moment."
            )
            return {"text": text, "sources": [], "steps": []}


customer = current_customer()

if "messages" not in st.session_state:
    new_chat()

with st.sidebar:
    st.button(
        "New chat", icon=":material/add_comment:", width="stretch", on_click=new_chat
    )
    if customer:
        st.subheader("Your orders")
        orders = services.store().orders_of(customer.email)[:5]
        if not orders:
            st.caption("No orders yet. Place one in the Shop.")
        for order in orders:
            with st.container(border=True, gap="xsmall"):
                st.markdown(f"**{order['id']}**")
                st.caption(f"{order['items'][0]['name']}, {ORDER_STATUS[order['status']][0]}")
                with st.container(horizontal=True, gap="xsmall"):
                    st.button(
                        "Track",
                        key=f"track_{order['id']}",
                        size="small",
                        on_click=ask_about,
                        args=(order["id"], "Where is my order"),
                    )
                    st.button(
                        "Refund",
                        key=f"refund_{order['id']}",
                        size="small",
                        on_click=ask_about,
                        args=(order["id"], "I changed my mind and want a refund for"),
                    )

if not os.getenv("GEMINI_API_KEY"):
    st.title("How can we help?")
    st.info(
        "Add GEMINI_API_KEY to the .env file and restart the app to use the chat. "
        "The other pages work without it.",
        title="The chat needs a Gemini key",
        icon=":material/key:",
    )
    st.stop()

typed = st.chat_input(
    "Type your question", max_chars=MAX_MESSAGE_LENGTH, submit_mode="disable"
)
question = typed or st.session_state.pop("next_question", None)

if not st.session_state.messages:
    welcome = st.empty()
    with welcome.container():
        st.title("How can we help?")
        st.caption(
            "Ask about store policies, your order, a payment or a refund."
            if customer
            else "Ask about store policies. Sign in to ask about your orders."
        )
        picked = st.pills(
            "Common questions",
            list(SUGGESTIONS),
            key=f"suggestions_{st.session_state.conversation_id}",
        )
    question = question or SUGGESTIONS.get(picked)
    if question:
        welcome.empty()

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        if message["role"] == "user":
            st.markdown(message["text"])
        else:
            show_reply(message)

if question:
    st.session_state.messages.append({"role": "user", "text": question})
    st.chat_message("user").markdown(question)
    with st.chat_message("assistant"):
        reply = get_reply(question)
    st.session_state.messages.append({"role": "assistant", **reply})
    # Draw the page again from the saved messages, so no reply can appear twice.
    st.rerun()
