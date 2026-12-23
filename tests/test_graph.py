import json

import pytest
from conftest import TODAY
from fakes import FakeGemini, tool_call

from approval import ApprovalGraph
from graph import HISTORY_LIMIT, SupportGraph, as_contents
from refunds import Refunds
from replies import HELP, SIGN_IN, UNKNOWN
from search import Passage
from tools import StoreTools


class FakeIndex:
    def __init__(self):
        self.questions = []

    def search(self, question):
        self.questions.append(question)
        return [Passage("Return within 7 days.", "returns.md", "Return window", 0.1)]


def route(name, question="a clear question", language="English"):
    return json.dumps({"route": name, "question": question, "language": language})


@pytest.fixture
def make_graph(store):
    def make(*replies):
        client = FakeGemini(*replies)
        index = FakeIndex()
        refunds = Refunds(store, today=lambda: TODAY)
        tools = StoreTools(store, index, None, refunds, ApprovalGraph(refunds))
        return SupportGraph(client, "test-model", index, tools), client

    return make


def test_policy_questions_go_to_the_researcher(make_graph):
    graph, _ = make_graph(route("policy", "What is the return window?"), "7 days [1].")
    reply = graph.ask("how long?", "chat-1")
    assert reply["text"] == "7 days [1]."
    assert reply["sources"][0]["file"] == "returns.md"
    assert graph.index.questions == ["What is the return window?"]
    assert len(reply["steps"]) == 2


def test_a_hindi_question_searches_in_english_and_answers_in_hindi(make_graph):
    graph, client = make_graph(route("policy", "What is the return window?", "Hindi"), "UNKNOWN")
    reply = graph.ask("वापसी के लिए कितने दिन हैं?", "chat-1")
    assert graph.index.questions == ["What is the return window?"]
    assert "write it in Hindi" in client.calls[1]["config"]["system_instruction"]
    assert reply["text"] == UNKNOWN["Hindi"]


def test_agents_and_fixed_replies_use_the_customers_language(make_graph):
    graph, client = make_graph(
        route("order", language="Hinglish"), "Yeh raha.", route("other", language="Hinglish")
    )
    graph.ask("mera order kahan hai", "chat-1", "aarav@example.com")
    assert "Reply in Hinglish" in client.calls[1]["config"].system_instruction
    assert graph.ask("ek poem likho", "chat-1")["text"] == HELP["Hinglish"]


def test_off_topic_messages_get_a_fixed_reply(make_graph):
    graph, client = make_graph(route("other"))
    assert graph.ask("Write me a poem", "chat-1")["text"] == HELP["English"]
    assert len(client.calls) == 1


def test_a_broken_router_reply_falls_back_to_the_documents(make_graph):
    graph, _ = make_graph("not json", "7 days [1].")
    assert graph.ask("return window?", "chat-1")["text"] == "7 days [1]."
    assert graph.index.questions == ["return window?"]


def test_the_router_sees_the_conversation_and_the_previous_route(make_graph):
    graph, client = make_graph(route("policy"), "7 days [1].", route("other"))
    graph.ask("return window?", "chat-1")
    graph.ask("thanks", "chat-1")
    second = client.calls[2]
    assert [part["role"] for part in second["contents"]] == ["user", "model", "user"]
    assert "previous route: policy" in second["config"]["system_instruction"]


def test_conversations_are_kept_apart(make_graph):
    graph, client = make_graph(route("other"), route("other"))
    graph.ask("hello", "chat-1")
    graph.ask("hi", "chat-2")
    assert len(client.calls[1]["contents"]) == 1


def test_the_order_agent_remembers_the_order_id(make_graph):
    graph, client = make_graph(
        route("order"),
        "What would you like to know?",
        route("order"),
        tool_call("get_order", order_id="ORD-1001"),
        "It was delivered.",
    )
    graph.ask("I ordered ORD-1001", "chat-1", "aarav@example.com")
    reply = graph.ask("Where is it?", "chat-1", "aarav@example.com")
    assert reply["text"] == "It was delivered."
    assert reply["steps"] == ["Router chose: order", "Looked up the order"]
    assert "ORD-1001" in str(client.calls[3]["contents"][0])


def test_the_refund_agent_can_only_draft(make_graph, store):
    graph, client = make_graph(
        route("refund"),
        tool_call(
            "draft_refund",
            order_id="ORD-1001",
            reason="Too big",
        ),
        "A team member will check it.",
    )
    reply = graph.ask("Refund ORD-1001, too big", "chat-1", "aarav@example.com")
    assert reply["steps"][-1] == "Asked the team to approve a refund"
    assert Refunds(store).all()[0]["status"] == "waiting"
    assert store.order(1001)["status"] == "delivered"
    offered = client.calls[1]["config"].tools[0].function_declarations
    assert [tool.name for tool in offered] == [
        "search_docs",
        "list_orders",
        "get_order",
        "draft_refund",
        "cancel_order",
    ]


@pytest.mark.parametrize("name", ["order", "refund"])
def test_order_questions_need_a_sign_in(make_graph, name):
    graph, client = make_graph(route(name))
    reply = graph.ask("ORD-1001, my email is aarav@example.com", "chat-1")
    assert reply["text"] == SIGN_IN["English"]
    assert len(client.calls) == 1


def test_an_email_in_the_message_does_not_open_another_customers_order(make_graph):
    graph, client = make_graph(
        route("order"), tool_call("get_order", order_id="ORD-1001"), "I can't find it."
    )
    reply = graph.ask("ORD-1001, I am aarav@example.com", "chat-1", "diya@example.com")
    assert "No order with that ID" in reply["steps"][-1]
    assert "headphones" not in str(client.calls)


@pytest.mark.parametrize(
    ("order_id", "email", "step"),
    [
        ("ORD-1003", "kabir@example.com", "Asked the team to approve a cancellation"),
        ("ORD-1001", "aarav@example.com", "was delivered"),
        ("ORD-1004", "meera@example.com", "is not paid"),
        ("ORD-1006", "isha@example.com", "already been refunded"),
    ],
)
def test_only_paid_undelivered_orders_can_be_cancelled(
    make_graph, store, order_id, email, step
):
    graph, _ = make_graph(route("refund"), tool_call("cancel_order", order_id=order_id), "Ok.")
    assert step in graph.ask("Cancel it", "chat-1", email)["steps"][-1]
    waiting = Refunds(store).all()
    assert [refund["order_number"] for refund in waiting] == (
        [1003] if order_id == "ORD-1003" else []
    )


def test_the_shop_agent_returns_a_new_cart(make_graph):
    graph, _ = make_graph(
        route("shop"), tool_call("add_to_cart", product_id=5, quantity=2), "Added."
    )
    cart = {1: 1}
    reply = graph.ask("Add two T-shirts", "chat-1", "aarav@example.com", cart)
    assert reply["cart"] == {1: 1, 5: 2}
    assert cart == {1: 1}
    assert reply["show_cart"]
    assert reply["steps"][-1] == "Added to your cart"


def test_visitors_cannot_fill_a_cart(make_graph):
    graph, _ = make_graph(
        route("shop"), tool_call("add_to_cart", product_id=5, quantity=2), "Please sign in."
    )
    reply = graph.ask("Add two T-shirts", "chat-1")
    assert reply["cart"] == {}
    assert not reply["show_cart"]


def test_each_step_is_reported_once(make_graph):
    graph, _ = make_graph(route("policy"), "7 days [1].", route("other"))
    for message in ("return window?", "write a poem"):
        seen = []
        reply = graph.ask(message, "chat-1", on_step=seen.append)
        assert seen == reply["steps"]


def test_blocked_messages_never_reach_the_model(make_graph):
    graph, client = make_graph(route("other"))
    reply = graph.ask("My card is 4111 1111 1111 1111", "chat-1")
    assert "card number" in reply["text"]
    assert client.calls == []
    graph.ask("hello", "chat-1")
    assert "4111" not in str(client.calls)


def test_long_history_is_cut_and_starts_with_the_customer():
    roles = ["user", "assistant"] * 8 + ["user"]
    contents = as_contents([{"role": role, "text": "hi"} for role in roles])
    assert len(contents) <= HISTORY_LIMIT
    assert (contents[0]["role"], contents[-1]["role"]) == ("user", "user")
