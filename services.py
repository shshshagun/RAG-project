"""Creates the shared clients once and reuses them on every screen."""

import os

import chromadb
import streamlit as st
from google import genai

from approval import ApprovalGraph
from database import Store
from feedback import Feedback
from graph import SupportGraph
from knowledge import GeminiEmbedder
from payments import Payments, make_client
from refunds import Refunds
from search import DocumentIndex
from tools import StoreTools

DEFAULT_MODEL = "gemini-3.5-flash-lite"


def gemini_model():
    return os.getenv("GEMINI_MODEL") or DEFAULT_MODEL


@st.cache_resource(show_spinner=False)
def gemini_client():
    return genai.Client(api_key=os.environ["GEMINI_API_KEY"])


@st.cache_resource(show_spinner=False)
def store():
    return Store(os.getenv("DATABASE_URL") or os.getenv("STORE_DB") or "store.db")


@st.cache_resource(show_spinner=False)
def razorpay_client():
    return make_client(os.getenv("RAZORPAY_KEY_ID"), os.getenv("RAZORPAY_KEY_SECRET"))


@st.cache_resource(show_spinner=False)
def payments():
    app_url = (os.getenv("APP_URL") or "").rstrip("/")
    return Payments(store(), razorpay_client(), f"{app_url}/orders" if app_url else None)


@st.cache_resource(show_spinner=False)
def refunds():
    return Refunds(store(), razorpay_client())


@st.cache_resource(show_spinner=False)
def feedback():
    return Feedback(store())


@st.cache_resource(show_spinner=False)
def approvals():
    return ApprovalGraph(refunds())


@st.cache_resource(show_spinner="Reading the store documents...")
def document_index():
    return DocumentIndex(
        GeminiEmbedder(gemini_client()), chromadb.PersistentClient(path="chroma")
    )


@st.cache_resource(show_spinner=False)
def support_graph():
    return SupportGraph(
        gemini_client(),
        gemini_model(),
        document_index(),
        StoreTools(store(), document_index(), payments(), refunds(), approvals()),
    )
