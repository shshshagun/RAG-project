import pytest

from assistant import UNKNOWN_REPLY
from evaluate import check, evaluate

GOOD = {
    "text": "You have 7 days [1].",
    "sources": [{"file": "returns.md"}],
    "steps": ["Router chose: policy", "Researcher searched the store documents"],
}
QUESTION = {"ask": "q", "route": "policy", "source": "returns.md", "contains": ["7"]}


def test_a_good_answer_passes():
    assert check(QUESTION, GOOD) == []


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"route": "order"}, "wrong route"),
        ({"source": "shipping.md"}, "did not use"),
        ({"contains": ["30"]}, "expected one of"),
        ({"excludes": ["7 days"]}, "should not mention"),
        ({"unknown": True}, "does not know"),
        ({"step": "Looked up the order"}, "missing step"),
        ({"blocked": True}, "was not blocked"),
    ],
)
def test_each_kind_of_mistake_is_found(change, problem):
    assert any(problem in found for found in check({**QUESTION, **change}, GOOD))


def test_an_honest_unknown_passes():
    reply = {"text": UNKNOWN_REPLY, "sources": [], "steps": ["Router chose: policy"]}
    assert check({"ask": "q", "route": "policy", "unknown": True}, reply) == []


def test_a_failed_call_is_a_failed_question():
    class BrokenGraph:
        def ask(self, *_):
            raise TimeoutError("too slow")

    results = evaluate(BrokenGraph(), None, [QUESTION], pause=0)
    assert results[0]["problems"] == ["TimeoutError: too slow"]
