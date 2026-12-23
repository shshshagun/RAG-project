"""The agent graph: a router sends each message to the right specialist."""

import json
import operator
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from agent import run_agent
from assistant import answer
from guardrails import message_problem
from replies import HELP, LANGUAGES, SIGN_IN

HISTORY_LIMIT = 10

ROUTER_INSTRUCTIONS = """You sort messages for an online store's support assistant.
Read the conversation and classify the customer's last message:
- policy: a general question about store rules, for example how shipping, payments, returns
  or refunds work, or how many days there are to return something
- order: the customer wants to see, check or pay for an order they already placed, or
  wants proof of a refund they already got
- shop: finding, choosing or comparing products, the cart, buying something new, or
  ordering the same items again
- refund: the customer asks you to return or cancel something they ordered, or to give
  their money back
- other: anything that is not about this store

Asking whether or how something is possible is policy, even about cancelling, returns or
refunds: "Can I cancel after paying?" is policy, but "Cancel my order" is refund.

If the message continues the previous topic, for example it only gives an order
ID or a reason, keep the previous route: {previous}.

Also rewrite the last message as one question that makes sense on its own. Write it in
English, because the store's documents are in English.

Name the language of the last message: English, Hindi (Hindi words in the Devanagari
script) or Hinglish (Hindi words in the Latin script). For anything else, or if the
message is only an ID or a number, use the previous language: {language}.
"""

ORDER_INSTRUCTIONS = """You are the order agent for an online store.
The customer is signed in, and the tools only see that customer's orders.
Never ask for an email address. If the order ID is missing, use list_orders to find it.
If more than one order could be meant, ask which one. Never guess an order ID.
Look orders up again each time, because their status can change during the chat.
If an order has a refund_request, always mention its result together with the status.
If a tool returns an error, explain it plainly.
If the customer asks for proof of a refund, use get_order. The app shows the
receipt below your reply, so answer in one sentence and never copy the receipt itself.
Only state facts that a tool returned, and copy payment links exactly. Keep replies short and friendly.
"""

SHOP_INSTRUCTIONS = """You are the shop agent for an online store.
Help the customer find, compare and choose products, and fill the cart.
Use list_products to find product IDs and prices. Only state facts that a tool returned.
Change the cart only when the customer asks for it. To set a new quantity, remove the
product and then add the right number. To repeat an old order, use reorder.
After changing the cart, always tell the customer its new total.
If you have no cart tools, the customer is not signed in. Ask them to sign in first.
You cannot place an order. The customer does that with the Place order button, which
appears below your reply. Never say that an order was placed.
If a tool returns an error, explain it plainly. Keep replies short and friendly.
"""

# Only for Hinglish messages, because "do" is also an English word.
HINGLISH_HINT = '"Do" before a product means two, and after a verb it means "please".\n'

REFUND_INSTRUCTIONS = """You are the refund agent for an online store.
The customer is signed in, and the tools only see that customer's orders.
You need the order ID and a short reason. If the order ID is missing, use list_orders to
find it. If more than one order could be meant, ask which one. If the reason is missing,
ask for it. Never guess either of them, and never ask for an email address.
Once you have both, use draft_refund. To cancel an order that has not been delivered, use
cancel_order instead, which needs no reason. Each tool checks the store's rules for you.
The tool's result says what happened. Say that an order is cancelled or refunded only if
the result says so, and then give the refund ID. If it needs the team, say that it is only
a request, and never say "shortly" or "soon", or that it will be approved.
If the customer asks for proof of a refund, use get_order. The app shows the
receipt below your reply, so answer in one sentence and never copy the receipt itself.
Look orders up again each time, because their status can change during the chat.
If an order has a refund_request, always mention its result together with the status.
If a tool returns an error, explain it plainly. Keep replies short and kind.
"""


class ChatState(TypedDict, total=False):
    messages: Annotated[list, operator.add]  # Remembered for the whole conversation
    email: str | None  # The signed-in customer. Set by the app, not by the model.
    cart: dict  # A copy of the visitor's cart: {product ID: quantity}
    route: str
    question: str  # The last message as one English question
    language: str
    receipt_for: str | None  # The order whose refund receipt the chat shows
    sources: list
    steps: list


def as_contents(messages):
    """Convert the latest messages into Gemini's format, starting with the customer."""
    recent = messages[-HISTORY_LIMIT:]
    while recent and recent[0]["role"] != "user":
        recent = recent[1:]
    return [
        {
            "role": "user" if message["role"] == "user" else "model",
            "parts": [{"text": message["text"]}],
        }
        for message in recent
    ]


class SupportGraph:
    routes = ("policy", "shop", "order", "refund", "other")

    def __init__(self, client, model, index, tools):
        self.client = client
        self.model = model
        self.index = index
        self.tools = tools
        self.graph = self._build()

    def ask(self, text, conversation_id, email=None, cart=None, on_step=None):
        """Send one message and return the reply with its sources, steps and cart.

        email is the signed-in customer's address, or None.
        cart is not changed. The reply holds the new cart, and the app saves it.
        on_step is called with each finished step, so the screen can show progress.
        """
        thread = {"configurable": {"thread_id": conversation_id}}
        saved = self.graph.get_state(thread).values.get("messages", [])
        asked = sum(message["role"] == "user" for message in saved)
        if problem := message_problem(text, asked):
            # Blocked messages are not remembered and never reach the model.
            return {"text": problem, "sources": [], "steps": ["Stopped by a safety check"]}

        shown = 0
        for state in self.graph.stream(
            {
                "messages": [{"role": "user", "text": text}],
                "email": email,
                "cart": dict(cart or {}),
                "receipt_for": None,
                "sources": [],
                "steps": [],
            },
            thread,
            stream_mode="values",
        ):
            for step in state["steps"][shown:]:
                if on_step:
                    on_step(step)
            shown = len(state["steps"])
        shown_order = {"order": state["receipt_for"]} if state["receipt_for"] else {}
        return {
            **shown_order,
            "text": state["messages"][-1]["text"],
            "sources": state["sources"],
            "steps": state["steps"],
            "cart": state["cart"],
            "show_cart": state["route"] == "shop" and bool(state["cart"]),
        }

    def _build(self):
        builder = StateGraph(ChatState)
        builder.add_node("router", self.router)
        builder.add_node("policy", self.researcher)
        builder.add_node("shop", self.shop_agent)
        builder.add_node("order", self.order_agent)
        builder.add_node("refund", self.refund_agent)
        builder.add_node("other", self.off_topic)
        builder.add_edge(START, "router")
        builder.add_conditional_edges(
            "router", lambda state: state["route"], list(self.routes)
        )
        for route in self.routes:
            builder.add_edge(route, END)
        return builder.compile(checkpointer=InMemorySaver())

    def router(self, state):
        last_message = state["messages"][-1]["text"]
        response = self.client.models.generate_content(
            model=self.model,
            contents=as_contents(state["messages"]),
            config={
                "system_instruction": ROUTER_INSTRUCTIONS.format(
                    previous=state.get("route", "none"),
                    language=state.get("language", "English"),
                ),
                "response_mime_type": "application/json",
                "response_json_schema": {
                    "type": "object",
                    "properties": {
                        "route": {"type": "string", "enum": list(self.routes)},
                        "question": {"type": "string"},
                        "language": {"type": "string", "enum": list(LANGUAGES)},
                    },
                    "required": ["route", "question", "language"],
                },
            },
        )
        try:
            choice = json.loads(response.text)
            route, question = choice["route"], choice["question"]
            language = choice.get("language")
        except (TypeError, ValueError, KeyError):
            route, question, language = "policy", last_message, None
        if route not in self.routes:
            route = "policy"
        return {
            "route": route,
            "question": question or last_message,
            "language": language if language in LANGUAGES else "English",
            "steps": [f"Router chose: {route}"],
        }

    def researcher(self, state):
        reply = answer(
            state["question"], self.index, self.client, self.model, state["language"]
        )
        return {
            "messages": [{"role": "assistant", "text": reply.text}],
            "sources": reply.sources,
            "steps": state["steps"] + ["Researcher searched the store documents"],
        }

    def shop_agent(self, state):
        cart = dict(state["cart"])
        tools = self.tools.shop_tools(state["email"], cart)
        hint = HINGLISH_HINT if state["language"] == "Hinglish" else ""
        return {**self._run(state, SHOP_INSTRUCTIONS + hint, tools), "cart": cart}

    def order_agent(self, state):
        return self._specialist(state, ORDER_INSTRUCTIONS, self.tools.order_tools)

    def refund_agent(self, state):
        return self._specialist(state, REFUND_INSTRUCTIONS, self.tools.refund_tools)

    def _specialist(self, state, instructions, tools_for):
        if not state["email"]:
            return {"messages": [{"role": "assistant", "text": SIGN_IN[state["language"]]}]}
        shown = []
        reply = self._run(state, instructions, tools_for(state["email"], shown))
        # With more than one receipt, the text lists them and the chat shows the last.
        return {**reply, "receipt_for": shown[-1] if shown else None}

    def _run(self, state, instructions, tools):
        instructions += f"Reply in {state['language']}.\n"
        text, used = run_agent(
            self.client, self.model, instructions, as_contents(state["messages"]), tools
        )
        return {
            "messages": [{"role": "assistant", "text": text}],
            "steps": state["steps"] + used,
        }

    def off_topic(self, state):
        return {"messages": [{"role": "assistant", "text": HELP[state["language"]]}]}
