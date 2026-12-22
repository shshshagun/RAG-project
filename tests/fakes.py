"""Stand-ins for outside services, so the tests need no keys or internet."""

import re
import zlib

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
