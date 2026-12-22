"""Stand-ins for outside services, so the tests need no keys or internet."""

import re
import zlib
from types import SimpleNamespace

from google.genai import types

SIZE = 512


class WordEmbedder:
    """Counts words instead of understanding them. Good enough for tests."""

    name = "test-words"

    def __init__(self):
        self.document_calls = 0

    def embed_documents(self, texts):
        self.document_calls += 1
        return [self._embed(text) for text in texts]

    def embed_question(self, question):
        return self._embed(question)

    def _embed(self, text):
        vector = [0.001] * SIZE
        for word in re.findall(r"[a-z0-9]{4,}", text.lower()):
            vector[zlib.crc32(word.encode()) % SIZE] += 1.0
        return vector


class FakeGemini:
    """Returns prepared replies in order and records what it was asked."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []
        self.models = self

    def generate_content(self, *, model, contents, config=None):
        self.calls.append({"contents": list(contents), "config": config})
        reply = self.replies.pop(0)
        return SimpleNamespace(text=reply, function_calls=None) if isinstance(reply, str) else reply


def tool_call(name, **arguments):
    """A model reply that asks for one tool to be run."""
    call = types.FunctionCall(id=f"call-{name}", name=name, args=arguments)
    content = types.Content(role="model", parts=[types.Part(function_call=call)])
    return types.GenerateContentResponse(candidates=[types.Candidate(content=content)])
