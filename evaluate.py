"""Ask the real assistant 30 questions and score the answers.

Run with: python evaluate.py
It needs GEMINI_API_KEY. It uses a temporary database, so store.db is not changed.
"""

import argparse
import json
import os
import tempfile
import time
from datetime import date
from pathlib import Path

import chromadb
from dotenv import load_dotenv

from approval import ApprovalGraph
from database import Store
from graph import SupportGraph
from knowledge import GeminiEmbedder, make_gemini_client
from payments import Payments
from refunds import Refunds
from replies import UNKNOWN
from search import DocumentIndex
from tools import StoreTools

FOLDER = Path(__file__).parent / "evals"


def check(question, reply):
    """Return a list of what is wrong with a reply. An empty list means it passed."""
    steps = " | ".join(reply["steps"])
    text = reply["text"].lower()
    problems = []
    if question.get("blocked"):
        if "safety check" not in steps:
            problems.append("was not blocked")
    elif f"Router chose: {question['route']}" not in steps:
        problems.append(f"wrong route ({steps})")
    if "source" in question and question["source"] not in [
        source["file"] for source in reply["sources"]
    ]:
        problems.append(f"did not use {question['source']}")
    if question.get("unknown") and reply["text"] != UNKNOWN["English"]:
        problems.append("should have said it does not know")
    if question.get("step", "") not in steps:
        problems.append(f"missing step: {question['step']}")
    words = question.get("contains", [])
    if words and not any(word.lower() in text for word in words):
        problems.append(f"expected one of {words}")
    for word in question.get("excludes", []):
        if word.lower() in text:
            problems.append(f"should not mention {word}")
    return problems


def evaluate(graph, index, questions, pause):
    results = []
    for number, question in enumerate(questions, 1):
        if number > 1:
            time.sleep(pause)
        topic = "blocked" if question.get("blocked") else question["route"]
        result = {"ask": question["ask"], "topic": topic, "reply": "", "distance": None}
        try:
            reply = graph.ask(
                question["ask"], f"question-{number}", question.get("customer")
            )
            result["reply"] = reply["text"]
            result["problems"] = check(question, reply)
            if question.get("route") == "policy":
                result["distance"] = round(index.search(question["ask"])[0].distance, 3)
        except Exception as error:  # A failed call counts as a failed question.
            result["problems"] = [f"{type(error).__name__}: {error}"]
        results.append(result)
        print(f"{number:2}. {'FAIL' if result['problems'] else 'pass'}  {question['ask']}")
        for problem in result["problems"]:
            print(f"      {problem}")
    return results


def print_distances(questions, results):
    """Help choose MAX_DISTANCE: it should sit between these two groups."""
    known, unknown = [], []
    for question, result in zip(questions, results):
        if result["distance"] is not None:
            (unknown if question.get("unknown") else known).append(result["distance"])
    if known and unknown:
        print(f"Furthest match for a question we can answer:  {max(known)}")
        print(f"Closest match for a question we can't answer: {min(unknown)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pause", type=float, default=15, help="seconds between questions (free quota)"
    )
    options = parser.parse_args()
    load_dotenv()
    if not os.getenv("GEMINI_API_KEY"):
        raise SystemExit("Add GEMINI_API_KEY to the .env file first.")

    client = make_gemini_client(os.environ["GEMINI_API_KEY"])
    model = os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
    questions = json.loads((FOLDER / "questions.json").read_text(encoding="utf-8"))
    index = DocumentIndex(GeminiEmbedder(client), chromadb.PersistentClient("chroma"))
    with tempfile.TemporaryDirectory() as folder:
        store = Store(Path(folder) / "evaluation.db")
        refunds = Refunds(store)
        tools = StoreTools(
            store, index, Payments(store, None), refunds, ApprovalGraph(refunds)
        )
        graph = SupportGraph(client, model, index, tools)
        results = evaluate(graph, index, questions, options.pause)

    passed = sum(not result["problems"] for result in results)
    print(f"\nScore: {passed} of {len(results)}")
    print_distances(questions, results)
    summary = {
        "date": date.today().isoformat(),
        "model": model,
        "passed": passed,
        "total": len(results),
        "results": results,
    }
    # The Results page of the app shows this file.
    text = json.dumps(summary, indent=2, ensure_ascii=False) + "\n"
    (FOLDER / "results.json").write_text(text, encoding="utf-8", newline="\n")
    print("Saved to evals/results.json")


if __name__ == "__main__":
    main()
