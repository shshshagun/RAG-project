"""Creates the shared clients once and reuses them on every screen."""

import os

import chromadb
import streamlit as st
from google import genai

from graph import SupportGraph
from knowledge import GeminiEmbedder
from search import DocumentIndex

DEFAULT_MODEL = "gemini-flash-latest"


def gemini_model():
    return os.getenv("GEMINI_MODEL") or DEFAULT_MODEL


@st.cache_resource(show_spinner=False)
def gemini_client():
    return genai.Client(api_key=os.environ["GEMINI_API_KEY"])


@st.cache_resource(show_spinner="Reading the store documents...")
def document_index():
    return DocumentIndex(
        GeminiEmbedder(gemini_client()), chromadb.PersistentClient(path="chroma")
    )


@st.cache_resource(show_spinner=False)
def support_graph():
    return SupportGraph(gemini_client(), gemini_model(), document_index())
