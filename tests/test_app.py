from pathlib import Path

import pytest
import streamlit as st
from fakes import FakeRazorpay
from streamlit.testing.v1 import AppTest

import services

APP = str(Path(__file__).parent.parent / "app.py")


class FakeGraph:
    def ask(self, text, conversation_id, email=None, cart=None, on_step=None):
        source = {"number": 1, "file": "returns.md", "section": "Return window", "text": ""}
        return {"text": f"Reply to: {text}", "sources": [source], "steps": ["Searched"]}


@pytest.fixture(autouse=True)
def settings(monkeypatch, target):
    """Give every test its own database, and no real keys even if .env has some."""
    keys = ("GEMINI_API_KEY", "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "TEAM_PASSWORD")
    for name in (*keys, "APP_URL"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("DATABASE_URL", target)
    st.cache_resource.clear()
    yield
    st.cache_resource.clear()


@pytest.fixture
def chat(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    monkeypatch.setattr("services.support_graph", FakeGraph)
    return AppTest.from_file(APP, default_timeout=20).run()


def open_app(page=None, demo=None):
    at = AppTest.from_file(APP, default_timeout=20)
    if demo:
        at.session_state["demo_customer"] = f"{demo}@example.com"
    at.run()
    return at.switch_page(page).run() if page else at


def test_an_unreachable_database_is_explained(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret-word@127.0.0.1:1/shop")
    monkeypatch.setattr("connections.WAIT", 1)
    at = open_app()
    assert not at.exception
    assert "database could not be reached" in at.error[0].value
    assert "secret-word" not in str(at)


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


def test_an_answer_can_be_rated_and_the_team_sees_it(chat, monkeypatch):
    chat.chat_input[0].set_value("How long to return?").run()
    key = f"rating_{chat.session_state['messages'][1]['id']}"
    for rating, saved in ((1, [1]), (0, [0]), (None, [])):
        chat.feedback(key=key).set_value(rating).run()
        assert not chat.exception
        assert [r["helpful"] for r in services.feedback().all()] == saved
    chat.feedback(key=key).set_value(0).run()
    monkeypatch.setenv("TEAM_PASSWORD", "example-only")
    at = open_app("app_pages/team.py")
    sign_in(at, "example-only")
    assert at.dataframe[0].value["Question"][0] == "How long to return?"


def test_a_blocked_message_cannot_be_rated(chat, monkeypatch):
    class BlockingGraph:
        def ask(self, *_):
            return {"text": "No.", "sources": [], "steps": ["Stopped by a safety check"]}

    monkeypatch.setattr("services.support_graph", BlockingGraph)
    chat.chat_input[0].set_value("4111 1111 1111 1111").run()
    assert not chat.exception
    assert "id" not in chat.session_state["messages"][1]


def test_a_suggestion_is_asked_once(chat):
    chat.pills[0].set_value(chat.pills[0].options[0]).run()
    assert not chat.exception
    assert [m["role"] for m in chat.session_state["messages"]] == ["user", "assistant"]
    chat.run()
    assert len(chat.session_state["messages"]) == 2


def test_an_order_can_be_placed_and_paid_in_the_chat(chat, monkeypatch):
    class ShopGraph:
        def ask(self, text, conversation_id, email, cart, on_step):
            reply = {"text": "Added.", "sources": [], "steps": [], "show_cart": True}
            return {**reply, "cart": {5: 2}}

    razorpay = FakeRazorpay()
    monkeypatch.setattr("services.razorpay_client", lambda: razorpay)
    monkeypatch.setattr("services.support_graph", ShopGraph)
    chat.session_state["demo_customer"] = "aarav@example.com"
    chat.chat_input[0].set_value("Add two T-shirts").run()
    assert chat.session_state["cart"] == {5: 2}
    assert services.store().order(1031) is None
    chat.button(key="chat_place_order").click().run()
    assert not chat.exception
    assert not chat.session_state["cart"]
    assert "chat_place_order" not in [button.key for button in chat.button]
    assert chat.link_button[0].value == "Pay Rs 798"
    razorpay.pay("plink_1")
    chat.button(key="refresh_ORD-1031").click().run()
    assert services.store().order(1031)["status"] == "confirmed"
    assert not chat.link_button


def test_a_demo_order_can_be_picked_and_the_chat_restarted(chat):
    chat.session_state["demo_customer"] = "aarav@example.com"
    chat.run()
    chat.button(key="track_ORD-1001").click().run()
    assert "ORD-1001" in chat.session_state["messages"][0]["text"]
    first = chat.session_state["conversation_id"]
    next(b for b in chat.sidebar.button if b.label == "New chat").click().run()
    assert chat.session_state["messages"] == []
    assert chat.session_state["conversation_id"] != first


def test_an_order_can_be_placed_from_the_shop():
    at = open_app("app_pages/shop.py", demo="aarav")
    at.button(key="add_5").click().run()
    at.button(key="shop_more_5").click().run()
    at.button(key="open_cart").click().run()
    at.button(key="place_order").click().run()
    assert not at.exception
    order = services.store().order(1031)
    assert (order["total"], order["status"]) == (798_00, "awaiting_payment")
    assert order["email"] == "aarav@example.com"
    assert at.session_state["open_order"] == "ORD-1031"


def test_shopping_needs_a_sign_in():
    at = open_app("app_pages/shop.py")
    at.button(key="add_1").click().run()
    assert not at.exception
    assert not at.session_state["cart"]
    at.button(key="use_demo").click().run()
    at.button(key="add_1").click().run()
    assert at.session_state["cart"] == {1: 1}


def test_a_visitor_can_sign_in_as_a_demo_customer_and_out_again():
    at = open_app("app_pages/orders.py")
    assert "open_ORD-1001" not in [button.key for button in at.button]
    at.button(key="sign_in_orders").click().run()
    at.button(key="use_demo").click().run()
    assert not at.exception
    assert at.button(key="open_ORD-1001")
    at.button(key="customer_sign_out").click().run()
    assert "open_ORD-1001" not in [button.key for button in at.button]


@pytest.mark.parametrize(("verified", "shown"), [(True, True), (False, False)])
def test_a_google_customer_needs_a_verified_email(monkeypatch, verified, shown):
    account = {
        "is_logged_in": True,
        "name": "Asha",
        "email": "Asha@example.org",
        "email_verified": verified,
    }
    monkeypatch.setattr("customer.google_account", lambda: account)
    services.store().create_order("Asha", "asha@example.org", {1: 1})
    at = open_app("app_pages/orders.py")
    assert not at.exception
    assert ("open_ORD-1031" in [button.key for button in at.button]) is shown


def test_another_customers_order_stays_hidden():
    at = open_app("app_pages/orders.py", demo="diya")
    at.session_state["open_order"] = "ORD-1001"
    at.run()
    assert not at.subheader
    assert "open_ORD-1001" not in [button.key for button in at.button]


def test_an_order_can_be_paid(monkeypatch):
    razorpay = FakeRazorpay()
    monkeypatch.setattr("services.razorpay_client", lambda: razorpay)
    at = open_app("app_pages/orders.py", demo="meera")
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
    at = open_app("app_pages/orders.py", demo="meera")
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
    assert at.session_state["demo_customer"] == "meera@example.com"
    assert at.subheader[0].value == "ORD-1004"
    assert services.store().order(1004)["status"] == "confirmed"
    assert not at.query_params


def test_a_payment_does_not_open_another_customers_order(monkeypatch):
    monkeypatch.setattr(
        "customer.google_account",
        lambda: {"is_logged_in": True, "email": "asha@example.org", "email_verified": True},
    )
    at = come_back_from_razorpay(monkeypatch)
    assert not at.exception
    assert not at.subheader


def test_a_faked_return_from_razorpay_shows_no_order(monkeypatch):
    at = come_back_from_razorpay(monkeypatch, razorpay_signature="made-up")
    assert "could not match" in at.error[0].value
    assert "ORD-1004" not in [heading.value for heading in at.subheader]
    assert services.store().order(1004)["status"] == "awaiting_payment"


def test_a_customer_can_ask_for_a_refund():
    at = open_app("app_pages/orders.py", demo="aarav")
    at.button(key="open_ORD-1001").click().run()
    at.button(key="ask_refund").click().run()
    at.text_area[0].set_value("Too big").run()
    at.button(key="send_refund_request").click().run()
    assert not at.exception
    assert services.refunds().for_order(1001)["status"] == "waiting"


def paid_order(razorpay, monkeypatch):
    """A new order of Aarav, paid in the pretend Razorpay."""
    monkeypatch.setattr("services.razorpay_client", lambda: razorpay)
    order = services.store().create_order("Aarav", "aarav@example.com", {5: 2})
    services.payments().payment_link(order)
    razorpay.pay("plink_1")
    services.payments().check(services.store().order(1031))


def test_a_new_order_is_refunded_at_once_with_a_receipt(monkeypatch):
    paid_order(FakeRazorpay(), monkeypatch)
    at = open_app("app_pages/orders.py", demo="aarav")
    at.button(key="open_ORD-1031").click().run()
    at.button(key="ask_refund").click().run()
    assert any("right away" in caption.value for caption in at.caption)
    at.text_area[0].set_value("Ordered twice").run()
    at.button(key="send_refund_request").click().run()
    assert not at.exception
    assert services.store().order(1031)["status"] == "refunded"
    assert "rfnd_1" in str([table.value.to_string() for table in at.table])


def test_the_chat_shows_a_refund_receipt(chat, monkeypatch):
    class RefundGraph:
        def ask(self, text, conversation_id, email, cart, on_step):
            services.approvals().request(services.store().order(1031), "Cancelled")
            return {"text": "Refunded.", "sources": [], "steps": [], "order": "ORD-1031"}

    paid_order(FakeRazorpay(), monkeypatch)
    monkeypatch.setattr("services.support_graph", RefundGraph)
    chat.session_state["demo_customer"] = "aarav@example.com"
    chat.chat_input[0].set_value("Cancel ORD-1031").run()
    assert not chat.exception
    shown = str([table.value.to_string() for table in chat.table])
    assert "rfnd_1" in shown and "pay_plink_1" in shown and "Rs 798" in shown


def test_the_refund_button_explains_why_it_is_off():
    at = open_app("app_pages/orders.py", demo="diya")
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


def test_a_team_member_can_ship_an_order(team, monkeypatch):
    paid_order(FakeRazorpay(), monkeypatch)
    sign_in(team, "example-only")
    team.button(key="ship_1031").click().run()
    assert not team.exception
    order = services.store().order(1031)
    assert order["status"] == "shipped" and order["shipped_at"]
    assert "ship_1031" not in [button.key for button in team.button]


def test_the_demo_data_can_be_reset(team):
    sign_in(team, "example-only")
    team.button(key="reset").click().run()
    team.button(key="confirm_reset").click().run()
    assert not team.exception
    assert services.refunds().all() == []


def test_the_results_page_shows_the_score_and_the_failures(monkeypatch):
    results = [
        {"ask": "Good?", "topic": "policy", "reply": "Yes.", "problems": []},
        {"ask": "Bad?", "topic": "policy", "reply": "No.", "problems": ["wrong route"]},
    ]
    summary = {"date": "2026-06-15", "model": "m", "passed": 1, "total": 2, "results": results}
    monkeypatch.setattr("services.evaluation_results", lambda: summary)
    at = open_app("app_pages/results.py")
    assert not at.exception
    assert [metric.value for metric in at.metric] == ["1 of 2", "1 of 2"]
    assert list(at.dataframe[0].value["Result"]) == ["Failed", "Passed"]


def test_the_results_page_works_before_the_first_measurement(monkeypatch):
    monkeypatch.setattr("services.evaluation_results", lambda: None)
    at = open_app("app_pages/results.py")
    assert not at.exception
    assert "evaluate.py" in at.info[0].value
