"""Streamlit chat screen. Run with: streamlit run app.py"""

import os

import streamlit as st
from dotenv import load_dotenv
from google import genai

from assistant import answer

load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")
model = os.getenv("GEMINI_MODEL", "gemini-flash-latest")

st.title("ResolveAI")
st.caption("Ask about returns, refunds and shipping.")

if not api_key:
    st.warning("Add GEMINI_API_KEY to a .env file, then restart the app.")
    st.stop()

if "messages" not in st.session_state:
    st.session_state.messages = []

for message in st.session_state.messages:
    st.chat_message(message["role"]).write(message["text"])

if question := st.chat_input("Your question"):
    st.chat_message("user").write(question)
    try:
        reply = answer(question, genai.Client(api_key=api_key), model)
    except Exception as error:
        reply = f"The model could not be reached ({type(error).__name__}). Please try again."
    st.chat_message("assistant").write(reply)
    st.session_state.messages += [
        {"role": "user", "text": question},
        {"role": "assistant", "text": reply},
    ]
