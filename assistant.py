"""Answers policy questions using only passages found in the store documents (RAG)."""

import re
from dataclasses import dataclass, field

INSTRUCTIONS = """You are the support assistant for an online store.
Answer the question using only the numbered passages below.
Put the passage number after each fact, like this: [1].
Keep the answer short and friendly.

Passages:
{passages}
"""


@dataclass
class Answer:
    text: str
    sources: list = field(default_factory=list)


def answer(question, index, client, model):
    """Find relevant passages, then let the model answer from them."""
    passages = index.search(question)
    numbered = "\n\n".join(
        f"[{number}] {passage.text}" for number, passage in enumerate(passages, 1)
    )
    response = client.models.generate_content(
        model=model,
        contents=question,
        config={"system_instruction": INSTRUCTIONS.format(passages=numbered)},
    )
    text = (response.text or "").strip()
    if not text:
        return Answer("Sorry, I could not answer that. Please try again.")
    return Answer(text, cited_sources(text, passages))


def cited_sources(text, passages):
    """List the passages the answer points to, or all of them if it names none."""
    cited = {int(number) for number in re.findall(r"\[(\d+)\]", text)}
    sources = [
        {
            "number": number,
            "file": passage.source,
            "section": passage.section,
            "text": passage.text,
        }
        for number, passage in enumerate(passages, 1)
    ]
    return [source for source in sources if source["number"] in cited] or sources
