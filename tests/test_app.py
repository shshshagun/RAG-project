from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parent.parent / "app.py")


class FakeGraph:
    def ask(self, text, conversation_id, on_step=None):
        source = {"number": 1, "file": "returns.md", "section": "Return window", "text": ""}
        return {"text": f"Reply to: {text}", "sources": [source], "steps": ["Searched"]}


@pytest.fixture(autouse=True)
def settings(monkeypatch, tmp_path):
    """Give every test its own database, and no real keys even if .env has some."""
    for name in ("GEMINI_API_KEY", "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("STORE_DB", str(tmp_path / "app.db"))
    st.cache_resource.clear()
    yield
    st.cache_resource.clear()


@pytest.fixture
def chat(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    monkeypatch.setattr("services.support_graph", FakeGraph)
    return AppTest.from_file(APP, default_timeout=20).run()


def open_app(page=None):
    at = AppTest.from_file(APP, default_timeout=20).run()
    return at.switch_page(page).run() if page else at


def test_the_chat_explains_a_missing_key():
    at = open_app()
    assert not at.exception
    assert "GEMINI_API_KEY" in at.info[0].value
    assert not at.chat_input


def test_a_live_razorpay_key_stops_the_app(monkeypatch):
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_" + "live_example")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "secret")
    at = open_app()
    assert "Only Razorpay test keys" in at.error[0].value
    assert not at.info


def test_a_question_gets_a_reply_with_sources(chat):
    chat.chat_input[0].set_value("How long to return?").run()
    assert not chat.exception
    shown = [element.value for element in chat.markdown]
    assert "Reply to: How long to return?" in shown
    assert any("returns.md" in text for text in shown)
