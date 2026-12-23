"""Chat with the support agents."""

import os
import uuid

import streamlit as st

import services
from cart import cart_total
from customer import current_customer, sign_in_button
from guardrails import MAX_MESSAGE_LENGTH
from tools import rupees
from ui import ORDER_STATUS, show_payment, show_receipt, status_badge

SUGGESTIONS = {
    ":material/redeem: Find a gift": "Which gifts do you have under Rs 500?",
    ":material/compare_arrows: Compare": "Compare the smart watch and the headphones.",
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


def save_rating(message, key):
    rating = st.session_state[key]  # 1: thumbs up, 0: thumbs down, None: taken back
    if rating is None:
        services.feedback().remove(message["id"])
    else:
        services.feedback().save(message["id"], message["question"], message["text"], rating)


def show_rating(message):
    key = f"rating_{message['id']}"
    st.feedback("thumbs", key=key, on_change=save_rating, args=(message, key))


def place_order():
    """Only this button places an order. The agents have no tool for it."""
    if not cart:
        return
    order = services.store().create_order(customer.name, customer.email, cart)
    cart.clear()
    st.session_state.messages.append(
        {
            "role": "assistant",
            "text": f"Your order **{order['id']}** is saved. You can pay for it here.",
            "sources": [],
            "steps": [],
            "order": order["id"],
        }
    )


def show_cart_card():
    products = services.store().products()
    by_id = {product["id"]: product for product in products}
    items_total, shipping = cart_total(cart, products)
    with st.container(border=True):
        st.markdown("**Your cart**")
        rows = {
            f"{count} x {by_id[item]['name']}": rupees(by_id[item]["price"] * count)
            for item, count in cart.items()
        }
        rows["Shipping"] = rupees(shipping) if shipping else "Free"
        rows["Total"] = rupees(items_total + shipping)
        st.table(rows, border="horizontal")
        st.button(
            "Place order",
            type="primary",
            icon=":material/shopping_bag:",
            key="chat_place_order",
            on_click=place_order,
        )


def show_order_card(order_id, key):
    order = services.store().order_for_customer(order_id, customer.email)
    if order is None:
        return
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"**{order['id']}**, {rupees(order['total'])}", width="content")
            status_badge(ORDER_STATUS, order["status"])
        if order["status"] == "awaiting_payment":
            show_payment(order, order["id"])
        show_receipt(order, key)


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
                cart,
                on_step,
            )
        except Exception as error:
            text = (
                f"The assistant could not be reached ({type(error).__name__}). "
                "Please try again in a moment."
            )
            return {"text": text, "sources": [], "steps": []}


customer = current_customer()
cart = st.session_state.setdefault("cart", {})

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
                        "Reorder",
                        key=f"reorder_{order['id']}",
                        size="small",
                        on_click=ask_about,
                        args=(order["id"], "Add the same items to my cart as in"),
                    )
                    if order["status"] in ("confirmed", "shipped"):
                        st.button(
                            "Cancel",
                            key=f"cancel_{order['id']}",
                            size="small",
                            on_click=ask_about,
                            args=(order["id"], "Please cancel"),
                        )
                    if order["status"] == "delivered":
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
            "Find a product, fill your cart and pay, or ask about an order or our policies."
            if customer
            else "Ask about products and store policies. Sign in to shop or see your orders."
        )
        if customer is None:
            sign_in_button("chat")
        picked = st.pills(
            "Common questions",
            list(SUGGESTIONS),
            key=f"suggestions_{st.session_state.conversation_id}",
        )
    question = question or SUGGESTIONS.get(picked)
    if question:
        welcome.empty()

messages = st.session_state.messages
for number, message in enumerate(messages):
    with st.chat_message(message["role"]):
        if message["role"] == "user":
            st.markdown(message["text"])
        else:
            show_reply(message)
            if "id" in message:
                show_rating(message)
            if customer and "order" in message:
                show_order_card(message["order"], number)
            # Only under the latest reply, so there is never an old cart on the screen.
            if message is messages[-1] and message.get("show_cart") and customer and cart:
                show_cart_card()

if question:
    st.session_state.messages.append({"role": "user", "text": question})
    st.chat_message("user").markdown(question)
    with st.chat_message("assistant"):
        reply = get_reply(question)
    if "cart" in reply:
        cart.clear()
        cart.update(reply.pop("cart"))
    # Blocked messages may hold private details, such as a card number. They get no
    # rating, because a rating saves the question.
    if reply["steps"] and "safety check" not in reply["steps"][0]:
        reply |= {"id": uuid.uuid4().hex, "question": question}
    st.session_state.messages.append({"role": "assistant", **reply})
    # Draw the page again from the saved messages, so no reply can appear twice.
    st.rerun()
