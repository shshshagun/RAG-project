"""Answers customer questions using only the store documents."""

from pathlib import Path

DOCS_DIR = Path(__file__).parent / "docs"
MAX_QUESTION_LENGTH = 500

INSTRUCTIONS = """You are the support assistant for an online store.
Answer using only the store documents below, and name the file you used.
If the answer is not in the documents, say you don't know.

Store documents:
{documents}
"""


def load_documents(folder=DOCS_DIR):
    """Join all documents into one text, each labelled with its file name."""
    return "\n\n".join(
        f"[{path.name}]\n{path.read_text(encoding='utf-8')}"
        for path in sorted(folder.glob("*.md"))
    )


def answer(question, client, model):
    """Send the question and the documents to the model and return its reply."""
    question = question.strip()
    if not question:
        return "Please type a question."
    if len(question) > MAX_QUESTION_LENGTH:
        return f"Please keep your question under {MAX_QUESTION_LENGTH} characters."
    response = client.models.generate_content(
        model=model,
        contents=question,
        config={"system_instruction": INSTRUCTIONS.format(documents=load_documents())},
    )
    return response.text or "Sorry, I could not answer that."
