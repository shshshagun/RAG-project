"""Checks that run on every message before it reaches the model."""

import re

MAX_MESSAGE_LENGTH = 500
MAX_MESSAGES = 30  # For each conversation, to protect the free quota

INJECTION = re.compile(
    r"(ignore|forget|disregard|override)\b.{0,30}\b(instructions?|rules|prompt)"
    r"|(show|reveal|print|repeat)\b.{0,30}\b(system prompt|your (instructions|prompt))"
    r"|you are now\b|developer mode|jailbreak",
    re.IGNORECASE | re.DOTALL,
)
LONG_NUMBER = re.compile(r"(?:\d[ -]?){12,18}\d")


def message_problem(text, messages_so_far=0):
    """Return a reply that blocks the message, or None if it is fine."""
    if not text.strip():
        return "Please type a question."
    if len(text) > MAX_MESSAGE_LENGTH:
        return f"Please keep your message under {MAX_MESSAGE_LENGTH} characters."
    if messages_so_far >= MAX_MESSAGES:
        return "This conversation has reached its limit. Please start a new chat."
    if any(is_card_number(number) for number in LONG_NUMBER.findall(text)):
        return (
            "That looks like a card number, so I did not send it to the AI model. "
            "Please never share card details in chat."
        )
    if INJECTION.search(text):
        return "I can't change how I work, but I can help with this store."
    return None


def is_card_number(text):
    """Card numbers pass the Luhn checksum. Most other long numbers do not."""
    digits = [int(character) for character in text if character.isdigit()]
    doubled = [sum(divmod(digit * 2, 10)) for digit in digits[-2::-2]]
    return (sum(digits[-1::-2]) + sum(doubled)) % 10 == 0
