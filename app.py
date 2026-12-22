"""Streamlit chat screen. Run with: streamlit run app.py"""

import os
import uuid

import streamlit as st
from dotenv import load_dotenv

import services

MAX_QUESTION_LENGTH = 500

load_dotenv()


def show_sources(sources):
    if sources:
        with st.expander("Sources", icon=":material/menu_book:"):
            for source in sources:
                st.markdown(
                    f"**[{source['number']}]** `{source['file']}`: {source['section']}"
                )


st.title("ResolveAI")
st.caption("Ask about returns, refunds, shipping and payments.")

if not os.getenv("GEMINI_API_KEY"):
    st.warning("Add GEMINI_API_KEY to a .env file, then restart the app.")
    st.stop()

if "messages" not in st.session_state:
    st.session_state.messages = []
    st.session_state.conversation_id = uuid.uuid4().hex

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["text"])
        show_sources(message.get("sources"))

if question := st.chat_input("Your question", max_chars=MAX_QUESTION_LENGTH):
    st.session_state.messages.append({"role": "user", "text": question})
    st.chat_message("user").markdown(question)
    with st.chat_message("assistant"):
        try:
            with st.spinner("Working on it..."):
                reply = services.support_graph().ask(
                    question, st.session_state.conversation_id
                )
            text, sources = reply["text"], reply["sources"]
        except Exception as error:
            text = f"The model could not be reached ({type(error).__name__}). Please try again."
            sources = []
        st.markdown(text)
        show_sources(sources)
    st.session_state.messages.append(
        {"role": "assistant", "text": text, "sources": sources}
    )
