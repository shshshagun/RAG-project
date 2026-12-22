"""Chat with the support agents."""

import os
import uuid

import streamlit as st

import services

MAX_QUESTION_LENGTH = 500


def show_sources(sources):
    if sources:
        with st.expander("Sources", icon=":material/menu_book:"):
            for source in sources:
                st.markdown(
                    f"**[{source['number']}]** `{source['file']}`: {source['section']}"
                )


st.title("How can we help?")
st.caption("Ask about store policies, your order, a payment or a refund.")

if not os.getenv("GEMINI_API_KEY"):
    st.info(
        "Add GEMINI_API_KEY to the .env file and restart the app to use the chat.",
        title="The chat needs a Gemini key",
        icon=":material/key:",
    )
    st.stop()

if "messages" not in st.session_state:
    st.session_state.messages = []
    st.session_state.conversation_id = uuid.uuid4().hex

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["text"])
        show_sources(message.get("sources"))

if question := st.chat_input("Type your question", max_chars=MAX_QUESTION_LENGTH):
    st.session_state.messages.append({"role": "user", "text": question})
    st.chat_message("user").markdown(question)
    with st.chat_message("assistant"):
        try:
            with st.spinner("Working on it..."):
                reply = services.support_graph().ask(
                    question, st.session_state.conversation_id
                )
        except Exception as error:
            text = f"The assistant could not be reached ({type(error).__name__}). Please try again."
            reply = {"text": text, "sources": [], "steps": []}
        st.markdown(reply["text"])
        show_sources(reply["sources"])
    st.session_state.messages.append({"role": "assistant", **reply})
