"""Answers policy questions using only passages found in the store documents (RAG)."""

import os
import re
from dataclasses import dataclass, field

INSTRUCTIONS = """You are the support assistant for an online store.
Answer the question using only the numbered passages below.
Put the passage number after each fact, like this: [1].
Keep the answer short and friendly.
If the passages do not contain the answer, reply with only the word UNKNOWN.

Passages:
{passages}
"""

UNKNOWN_REPLY = (
    "I don't know. I couldn't find that in the store's documents, "
    "so please contact our support team."
)

# Passages further away than this are treated as unrelated (0 = same meaning).
# This is a starting value. Tune it with the distances printed by the evaluation script.
DEFAULT_MAX_DISTANCE = 0.5


def max_distance():
    return float(os.getenv("MAX_DISTANCE") or DEFAULT_MAX_DISTANCE)


@dataclass
class Answer:
    text: str
    sources: list = field(default_factory=list)


def answer(question, index, client, model):
    """Find relevant passages, then let the model answer from them."""
    limit = max_distance()
    passages = [p for p in index.search(question) if p.distance <= limit]
    if not passages:
        return Answer(UNKNOWN_REPLY)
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
    if text.strip(".").upper() == "UNKNOWN":
        return Answer(UNKNOWN_REPLY)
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
