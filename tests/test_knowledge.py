from types import SimpleNamespace

import pytest

from knowledge import BATCH_SIZE, GeminiEmbedder, split_documents


class FakeGemini:
    def __init__(self, drop_one=False):
        self.calls = []
        self.models = self
        self.drop_one = drop_one

    def embed_content(self, *, model, contents, config):
        self.calls.append((contents, config["task_type"]))
        vectors = [SimpleNamespace(values=[float(len(text))]) for text in contents]
        return SimpleNamespace(embeddings=vectors[1:] if self.drop_one else vectors)


def test_every_document_is_split_into_labelled_chunks():
    chunks = split_documents()
    assert len({chunk.source for chunk in chunks}) == 10
    assert len({chunk.id for chunk in chunks}) == len(chunks)
    window = next(chunk for chunk in chunks if chunk.section == "Return window")
    assert window.source == "returns.md"
    assert "within 7 days" in window.text


def test_long_sections_are_cut(tmp_path):
    (tmp_path / "long.md").write_text("# Long\n## Part\n" + "word " * 500)
    chunks = split_documents(tmp_path)
    assert len(chunks) > 1
    assert all(len(chunk.text) < 700 for chunk in chunks)


def test_documents_are_embedded_in_batches():
    client = FakeGemini()
    texts = ["a" * (number + 1) for number in range(BATCH_SIZE + 1)]
    vectors = GeminiEmbedder(client).embed_documents(texts)
    assert vectors == [[float(len(text))] for text in texts]
    assert [len(contents) for contents, _ in client.calls] == [BATCH_SIZE, 1]


def test_questions_use_the_query_task():
    client = FakeGemini()
    GeminiEmbedder(client).embed_question("hello")
    assert client.calls == [(["hello"], "RETRIEVAL_QUERY")]


def test_a_missing_embedding_is_an_error():
    with pytest.raises(ValueError):
        GeminiEmbedder(FakeGemini(drop_one=True)).embed_documents(["one", "two"])
