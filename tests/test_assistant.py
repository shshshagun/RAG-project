from types import SimpleNamespace

from assistant import MAX_QUESTION_LENGTH, answer, load_documents


class FakeClient:
    """Stands in for the Gemini client so tests need no key."""

    def __init__(self):
        self.calls = []
        self.models = self

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(text="7 days (returns.md)")


def test_loads_both_documents():
    documents = load_documents()
    assert "[returns.md]" in documents
    assert "[shipping.md]" in documents


def test_sends_documents_with_question():
    client = FakeClient()
    assert answer("How long to return?", client, "test-model") == "7 days (returns.md)"
    assert "within 7 days" in client.calls[0]["config"]["system_instruction"]


def test_rejects_empty_and_long_questions():
    client = FakeClient()
    answer("   ", client, "test-model")
    answer("a" * (MAX_QUESTION_LENGTH + 1), client, "test-model")
    assert client.calls == []
