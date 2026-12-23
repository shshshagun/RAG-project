"""Turns the store documents into chunks and embeddings."""

from dataclasses import dataclass
from pathlib import Path

from google import genai
from google.genai import types
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)

DOCS_DIR = Path(__file__).parent / "docs"
EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_SIZE = 768
BATCH_SIZE = 50


@dataclass(frozen=True)
class Chunk:
    """A small piece of a document, with where it came from."""

    id: str
    text: str
    source: str
    section: str


def split_documents(folder=DOCS_DIR):
    """Split every document at its headings, then cut any long section."""
    by_heading = MarkdownHeaderTextSplitter([("#", "title"), ("##", "section")])
    by_length = RecursiveCharacterTextSplitter(chunk_size=600, chunk_overlap=80)
    chunks = []
    for path in sorted(folder.glob("*.md")):
        sections = by_heading.split_text(path.read_text(encoding="utf-8"))
        for number, part in enumerate(by_length.split_documents(sections)):
            title = part.metadata.get("title", path.stem)
            section = part.metadata.get("section", title)
            chunks.append(
                Chunk(
                    id=f"{path.stem}-{number}",
                    # The headings give the embedding useful context.
                    text=f"{title} - {section}\n{part.page_content}",
                    source=path.name,
                    section=section,
                )
            )
    return chunks


def make_gemini_client(api_key):
    """Create the Gemini client. It tries again when the free model is overloaded."""
    retry = types.HttpRetryOptions(attempts=3, http_status_codes=[500, 503])
    return genai.Client(
        api_key=api_key, http_options=types.HttpOptions(retry_options=retry)
    )


class GeminiEmbedder:
    """Turns text into lists of numbers that capture its meaning."""

    name = f"{EMBEDDING_MODEL}-{EMBEDDING_SIZE}"

    def __init__(self, client):
        self.client = client

    def embed_documents(self, texts):
        vectors = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start : start + BATCH_SIZE]
            vectors += self._embed(batch, "RETRIEVAL_DOCUMENT")
        return vectors

    def embed_question(self, question):
        return self._embed([question], "RETRIEVAL_QUERY")[0]

    def _embed(self, texts, task_type):
        result = self.client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=texts,
            config={"task_type": task_type, "output_dimensionality": EMBEDDING_SIZE},
        )
        vectors = [embedding.values for embedding in result.embeddings]
        if len(vectors) != len(texts):
            raise ValueError(f"Expected {len(texts)} embeddings, got {len(vectors)}")
        return vectors
