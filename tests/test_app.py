from pathlib import Path

import pytest
import streamlit as st
from fakes import FakeRazorpay
from streamlit.testing.v1 import AppTest

import services

APP = str(Path(__file__).parent.parent / "app.py")


class FakeGraph:
    def ask(self, text, conversation_id, on_step=None):
        source = {"number": 1, "file": "returns.md", "section": "Return window", "text": ""}
        return {"text": f"Reply to: {text}", "sources": [source], "steps": ["Searched"]}


@pytest.fixture(autouse=True)
def settings(monkeypatch, tmp_path):
    """Give every test its own database, and no real keys even if .env has some."""
    keys = ("GEMINI_API_KEY", "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "TEAM_PASSWORD")
    for name in (*keys, "APP_URL"):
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
    shown = [element.value for element in [*chat.markdown, *chat.caption]]
    assert "Reply to: How long to return?" in shown
    assert any("returns.md" in text for text in shown)


def test_a_suggestion_is_asked_once(chat):
    chat.pills[0].set_value(chat.pills[0].options[0]).run()
    assert not chat.exception
    assert [m["role"] for m in chat.session_state["messages"]] == ["user", "assistant"]
    chat.run()
    assert len(chat.session_state["messages"]) == 2


def test_a_demo_order_can_be_picked_and_the_chat_restarted(chat):
    chat.button(key="track_ORD-1001").click().run()
    asked = chat.session_state["messages"][0]["text"]
    assert "ORD-1001" in asked and "aarav@example.com" in asked
    first = chat.session_state["conversation_id"]
    chat.sidebar.button[0].click().run()
    assert chat.session_state["messages"] == []
    assert chat.session_state["conversation_id"] != first


def test_an_order_can_be_placed_from_the_shop():
    at = open_app("app_pages/shop.py")
    at.button(key="add_5").click().run()
    at.button(key="shop_more_5").click().run()
    at.button(key="open_cart").click().run()
    assert not at.exception
    at.text_input[0].set_value("Asha")
    at.text_input[1].set_value("asha@example.com")
    at.form_submit_button[0].click().run()
    assert not at.exception
    order = services.store().order(1031)
    assert (order["total"], order["status"]) == (798_00, "awaiting_payment")
    assert at.session_state["open_order"] == ("ORD-1031", "asha@example.com")


def test_checkout_needs_a_valid_email():
    at = open_app("app_pages/shop.py")
    at.button(key="add_1").click().run()
    at.button(key="open_cart").click().run()
    at.text_input[0].set_value("Asha")
    at.text_input[1].set_value("not an email")
    at.form_submit_button[0].click().run()
    assert "valid email" in at.error[0].value
    assert services.store().order(1031) is None


def test_an_order_stays_hidden_for_the_wrong_email():
    at = open_app("app_pages/orders.py")
    at.text_input[0].set_value("ORD-1001")
    at.text_input[1].set_value("diya@example.com")
    at.form_submit_button[0].click().run()
    assert "No order matches" in at.error[0].value
    assert not at.subheader


def test_an_order_can_be_paid(monkeypatch):
    razorpay = FakeRazorpay()
    monkeypatch.setattr("services.razorpay_client", lambda: razorpay)
    at = open_app("app_pages/orders.py")
    at.button(key="open_ORD-1004").click().run()
    assert at.link_button[0].value == "Pay Rs 699"
    at.button(key="refresh_payment").click().run()
    assert services.store().order(1004)["status"] == "awaiting_payment"
    razorpay.pay("plink_1")
    at.button(key="refresh_payment").click().run()
    assert not at.exception
    assert services.store().order(1004)["status"] == "confirmed"


def test_a_failed_payment_link_can_be_tried_again(monkeypatch):
    razorpay = FakeRazorpay()
    monkeypatch.setattr("services.razorpay_client", lambda: razorpay)
    razorpay.payment_link = None  # Razorpay cannot be reached
    at = open_app("app_pages/orders.py")
    at.button(key="open_ORD-1004").click().run()
    assert "could not be reached" in at.error[0].value
    razorpay.payment_link = razorpay
    at.button(key="retry_payment").click().run()
    assert not at.error
    assert at.link_button[0].value == "Pay Rs 699"


def come_back_from_razorpay(monkeypatch, **changes):
    """Pay for ORD-1004, then open the web address that Razorpay sends people to."""
    razorpay = FakeRazorpay()
    monkeypatch.setattr("services.razorpay_client", lambda: razorpay)
    monkeypatch.setenv("APP_URL", "https://example.com/")
    services.payments().payment_link(services.store().order(1004))
    assert razorpay.links["plink_1"]["callback_url"] == "https://example.com/orders"
    razorpay.pay("plink_1")
    at = AppTest.from_file(APP, default_timeout=20).run()
    for name, value in {**razorpay.return_params("plink_1"), **changes}.items():
        at.query_params[name] = value
    return at.switch_page("app_pages/orders.py").run()


def test_the_order_opens_after_paying(monkeypatch):
    at = come_back_from_razorpay(monkeypatch)
    assert not at.exception
    assert "Payment received" in at.success[0].value
    assert at.subheader[0].value == "ORD-1004"
    assert services.store().order(1004)["status"] == "confirmed"
    assert not at.query_params


def test_a_faked_return_from_razorpay_shows_no_order(monkeypatch):
    at = come_back_from_razorpay(monkeypatch, razorpay_signature="made-up")
    assert "could not match" in at.error[0].value
    assert "ORD-1004" not in [heading.value for heading in at.subheader]
    assert services.store().order(1004)["status"] == "awaiting_payment"


def test_a_customer_can_ask_for_a_refund():
    at = open_app("app_pages/orders.py")
    at.button(key="open_ORD-1001").click().run()
    at.button(key="ask_refund").click().run()
    at.text_area[0].set_value("Too big").run()
    at.button(key="send_refund_request").click().run()
    assert not at.exception
    assert services.refunds().for_order(1001)["status"] == "waiting"


def test_the_refund_button_explains_why_it_is_off():
    at = open_app("app_pages/orders.py")
    at.button(key="open_ORD-1002").click().run()
    assert at.button(key="ask_refund").disabled
    assert any("return period has ended" in caption.value for caption in at.caption)


@pytest.fixture
def team(monkeypatch):
    monkeypatch.setenv("TEAM_PASSWORD", "example-only")
    order = services.store().order(1001)
    services.refunds().draft(order, "Too [big](https://example.com)")
    return open_app("app_pages/team.py")


def sign_in(at, password):
    at.text_input[0].set_value(password)
    at.form_submit_button[0].click().run()
    assert not at.exception


def test_the_team_page_is_locked_without_a_password_setting():
    at = open_app("app_pages/team.py")
    assert at.info[0].value.startswith("Set TEAM_PASSWORD")
    assert not at.text_input


def test_wrong_passwords_are_limited(team):
    for _ in range(5):
        assert not team.metric
        sign_in(team, "guess")
    assert "Too many" in team.error[0].value
    assert not team.text_input


def test_a_team_member_can_approve_a_refund(team):
    refund = services.refunds().for_order(1001)
    sign_in(team, "example-only")
    assert team.metric[0].value == "1"
    team.button(key=f"approve_{refund['id']}").click().run()
    assert services.refunds().for_order(1001)["status"] == "waiting"
    team.button(key="confirm_approval").click().run()
    assert not team.exception
    assert services.refunds().for_order(1001)["status"] == "refunded"
    assert team.dataframe[0].value["Order"][0] == "ORD-1001"


def test_a_team_member_can_reject_a_refund(team):
    refund = services.refunds().for_order(1001)
    sign_in(team, "example-only")
    team.button(key=f"reject_{refund['id']}").click().run()
    assert not team.exception
    assert services.refunds().for_order(1001)["status"] == "rejected"
    assert services.store().order(1001)["status"] == "delivered"


def test_the_demo_data_can_be_reset(team):
    sign_in(team, "example-only")
    team.button(key="reset").click().run()
    team.button(key="confirm_reset").click().run()
    assert not team.exception
    assert services.refunds().all() == []
