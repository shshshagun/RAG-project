"""Stores document chunks in ChromaDB and finds the ones closest to a question."""

import hashlib
from dataclasses import dataclass

from knowledge import split_documents


@dataclass(frozen=True)
class Passage:
    """A chunk found by a search. A smaller distance means a closer match."""

    text: str
    source: str
    section: str
    distance: float


class DocumentIndex:
    def __init__(self, embedder, chroma, chunks=None):
        self.embedder = embedder
        self.chroma = chroma
        self.chunks = split_documents() if chunks is None else chunks
        self.collection = self._load_or_build()

    def search(self, question, limit=4):
        found = self.collection.query(
            query_embeddings=[self.embedder.embed_question(question)],
            n_results=min(limit, len(self.chunks)),
        )
        return [
            Passage(text, info["source"], info["section"], distance)
            for text, info, distance in zip(
                found["documents"][0], found["metadatas"][0], found["distances"][0]
            )
        ]

    def _collection_name(self):
        """Changes whenever the documents or the embedding model change."""
        content = self.embedder.name + "".join(c.id + c.text for c in self.chunks)
        return "docs-" + hashlib.sha256(content.encode()).hexdigest()[:16]

    def _load_or_build(self):
        # Embeddings are always passed in, so Chroma's own model is switched off.
        collection = self.chroma.get_or_create_collection(
            self._collection_name(),
            embedding_function=None,
            configuration={"hnsw": {"space": "cosine"}},
        )
        if collection.count() != len(self.chunks):
            collection.upsert(
                ids=[chunk.id for chunk in self.chunks],
                documents=[chunk.text for chunk in self.chunks],
                metadatas=[
                    {"source": chunk.source, "section": chunk.section}
                    for chunk in self.chunks
                ],
                embeddings=self.embedder.embed_documents(
                    [chunk.text for chunk in self.chunks]
                ),
            )
        return collection
