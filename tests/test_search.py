import uuid

import chromadb
import pytest
from fakes import WordEmbedder

from knowledge import Chunk
from search import DocumentIndex


@pytest.fixture
def chroma():
    client = chromadb.EphemeralClient()
    yield client
    for collection in client.list_collections():
        client.delete_collection(collection.name)


def make_chunk(text):
    return Chunk(id=uuid.uuid4().hex, text=text, source="a.md", section="A")


def test_the_closest_chunk_comes_first(chroma):
    passages = DocumentIndex(WordEmbedder(), chroma).search(
        "warranty against manufacturing faults on electronics"
    )
    assert passages[0].source == "warranty.md"
    assert passages == sorted(passages, key=lambda passage: passage.distance)
    assert len(passages) == 4


def test_the_index_is_reused_when_nothing_changed(chroma):
    chunks = [make_chunk("shipping charges")]
    embedder = WordEmbedder()
    DocumentIndex(embedder, chroma, chunks)
    DocumentIndex(embedder, chroma, chunks)
    assert embedder.document_calls == 1


def test_the_index_is_rebuilt_when_a_document_changes(chroma):
    embedder = WordEmbedder()
    DocumentIndex(embedder, chroma, [make_chunk("shipping charges")])
    index = DocumentIndex(embedder, chroma, [make_chunk("gift cards")])
    assert embedder.document_calls == 2
    assert [p.text for p in index.search("gift cards")] == ["gift cards"]
