"""Pauses a refund until a person decides. New, unshipped orders do not need one."""

from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class ApprovalState(TypedDict, total=False):
    refund_id: str
    approved: bool


class ApprovalGraph:
    """ask_person (the graph stops here) -> send or reject"""

    def __init__(self, refunds):
        self.refunds = refunds
        builder = StateGraph(ApprovalState)
        builder.add_node("ask_person", self._ask_person)
        builder.add_node("send", self._send)
        builder.add_node("reject", self._reject)
        builder.add_edge(START, "ask_person")
        builder.add_conditional_edges(
            "ask_person",
            lambda state: "send" if state["approved"] is True else "reject",
            ["send", "reject"],
        )
        builder.add_edge("send", END)
        builder.add_edge("reject", END)
        self.graph = builder.compile(checkpointer=InMemorySaver())

    def request(self, order, reason):
        """Refund a new, unshipped order at once. Anything else waits for a person."""
        needs_approval = self.refunds.needs_approval(order)
        refund = self.refunds.draft(order, reason)
        if needs_approval:
            self.start(refund["id"])
        else:
            self.refunds.send(refund["id"])
        return self.refunds.get(refund["id"])

    def start(self, refund_id):
        """Run the graph up to the point where it waits for a person."""
        self.graph.invoke({"refund_id": refund_id}, self._thread(refund_id))

    def decide(self, refund_id, approved):
        """Continue the paused graph with the person's decision."""
        # The database keeps requests across restarts, but the paused graph lives
        # in memory. Start it again if it is gone or if this is a retry.
        if not self.graph.get_state(self._thread(refund_id)).next:
            self.start(refund_id)
        self.graph.invoke(Command(resume=approved), self._thread(refund_id))
        return self.refunds.get(refund_id)

    def _thread(self, refund_id):
        return {"configurable": {"thread_id": refund_id}}

    def _ask_person(self, state):
        return {"approved": interrupt({"refund_id": state["refund_id"]})}

    def _send(self, state):
        self.refunds.send(state["refund_id"])

    def _reject(self, state):
        self.refunds.reject(state["refund_id"])
