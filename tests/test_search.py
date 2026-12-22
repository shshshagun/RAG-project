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


@pytest.mark.parametrize(
    ("question", "source"),
    [
        ("Which items cannot be returned?", "returns.md"),
        ("What are the shipping charges?", "shipping.md"),
        ("Can a paid order be cancelled before delivery?", "cancellations.md"),
        ("Is cash on delivery available?", "payments.md"),
        ("What does the order status awaiting payment mean?", "order-tracking.md"),
        ("How do I report damaged items after delivery?", "damaged-items.md"),
        ("Can footwear be exchanged for another size?", "exchanges.md"),
        ("How long are gift cards valid?", "gift-cards.md"),
        ("When is the support team available?", "account-and-support.md"),
    ],
)
def test_common_questions_find_the_right_document(chroma, question, source):
    found = DocumentIndex(WordEmbedder(), chroma).search(question)
    assert source in [passage.source for passage in found]
