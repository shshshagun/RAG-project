from fakes import FakeGemini

from assistant import answer
from replies import UNKNOWN
from search import Passage

PASSAGES = [
    Passage("Return within 7 days.", "returns.md", "Return window", 0.1),
    Passage("Shipping costs Rs 49.", "shipping.md", "Shipping charges", 0.2),
]


class FakeIndex:
    def __init__(self, passages=PASSAGES):
        self.passages = passages

    def search(self, question):
        return self.passages


def files(reply):
    return [source["file"] for source in reply.sources]


def test_the_model_only_sees_the_found_passages():
    client = FakeGemini("You have 7 days [1].")
    reply = answer("How long to return?", FakeIndex(), client, "test-model")
    prompt = client.calls[0]["config"]["system_instruction"]
    assert "[1] Return within 7 days." in prompt
    assert reply.text == "You have 7 days [1]."


def test_only_cited_passages_are_listed_as_sources():
    reply = answer("q", FakeIndex(), FakeGemini("Rs 49 [2]."), "test-model")
    assert files(reply) == ["shipping.md"]
    assert reply.sources[0]["number"] == 2


def test_all_passages_are_listed_when_none_are_cited():
    reply = answer("q", FakeIndex(), FakeGemini("7 days."), "test-model")
    assert files(reply) == ["returns.md", "shipping.md"]


def test_an_empty_model_reply_is_handled():
    reply = answer("q", FakeIndex(), FakeGemini(""), "test-model")
    assert "could not answer" in reply.text
    assert reply.sources == []


def test_unrelated_passages_give_unknown_without_calling_the_model():
    far = [Passage("Gift cards", "gift-cards.md", "Limits", 0.9)]
    client = FakeGemini()
    reply = answer("Who won the match?", FakeIndex(far), client, "test-model")
    assert reply.text == UNKNOWN["English"]
    assert client.calls == []


def test_the_model_can_say_the_answer_is_unknown():
    reply = answer("q", FakeIndex(), FakeGemini("UNKNOWN."), "test-model")
    assert reply.text == UNKNOWN["English"]
    assert reply.sources == []


def test_the_distance_limit_can_be_changed(monkeypatch):
    monkeypatch.setenv("MAX_DISTANCE", "0.15")
    client = FakeGemini("7 days [1].")
    answer("q", FakeIndex(), client, "test-model")
    assert "Shipping" not in client.calls[0]["config"]["system_instruction"]
