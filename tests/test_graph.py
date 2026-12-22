import json

from fakes import FakeGemini

from graph import HELP_REPLY, SupportGraph
from search import Passage


class FakeIndex:
    def __init__(self):
        self.questions = []

    def search(self, question):
        self.questions.append(question)
        return [Passage("Return within 7 days.", "returns.md", "Return window", 0.1)]


def route(name, question="a clear question"):
    return json.dumps({"route": name, "question": question})


def make_graph(*replies):
    client = FakeGemini(*replies)
    return SupportGraph(client, "test-model", FakeIndex()), client


def test_policy_questions_go_to_the_researcher():
    graph, _ = make_graph(route("policy", "What is the return window?"), "7 days [1].")
    reply = graph.ask("how long?", "chat-1")
    assert reply["text"] == "7 days [1]."
    assert reply["sources"][0]["file"] == "returns.md"
    assert graph.index.questions == ["What is the return window?"]
    assert len(reply["steps"]) == 2


def test_off_topic_messages_get_a_fixed_reply():
    graph, client = make_graph(route("other"))
    assert graph.ask("Write me a poem", "chat-1")["text"] == HELP_REPLY
    assert len(client.calls) == 1


def test_a_broken_router_reply_falls_back_to_the_documents():
    graph, _ = make_graph("not json", "7 days [1].")
    assert graph.ask("return window?", "chat-1")["text"] == "7 days [1]."
    assert graph.index.questions == ["return window?"]


def test_the_router_sees_the_conversation_and_the_previous_route():
    graph, client = make_graph(route("policy"), "7 days [1].", route("other"))
    graph.ask("return window?", "chat-1")
    graph.ask("thanks", "chat-1")
    second = client.calls[2]
    assert [part["role"] for part in second["contents"]] == ["user", "model", "user"]
    assert "previous route: policy" in second["config"]["system_instruction"]


def test_conversations_are_kept_apart():
    graph, client = make_graph(route("other"), route("other"))
    graph.ask("hello", "chat-1")
    graph.ask("hi", "chat-2")
    assert len(client.calls[1]["contents"]) == 1
