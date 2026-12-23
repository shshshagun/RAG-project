import json
from pathlib import Path

from graph import SupportGraph

ROOT = Path(__file__).parent.parent
QUESTIONS = json.loads((ROOT / "evals/questions.json").read_text(encoding="utf-8"))


def test_the_question_set_is_valid():
    assert len(QUESTIONS) == 30
    assert len({question["ask"] for question in QUESTIONS}) == 30
    for question in QUESTIONS:
        assert question.get("blocked") or question["route"] in SupportGraph.routes
        if "source" in question:
            assert (ROOT / "docs" / question["source"]).exists()
