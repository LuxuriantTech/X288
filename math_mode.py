"""Translate short English questions into model-proposed, exact arithmetic."""

from fractions import Fraction
import re


_INSTRUCTION = (
    "Write one arithmetic expression to solve the problem. A calculator will evaluate it. "
    "Use the given numbers and only + - * / and parentheses. "
    "Return just the expression on one line. No equals sign, units or explanation."
)
_EXAMPLES = (
    (
        "A ferry carries 83 people. At the pier 27 leave and 16 board. How many are aboard now?",
        "83-27+16",
    ),
    ("Each of 13 trays holds 17 rolls. The baker sells 46 rolls. How many remain?", "13*17-46"),
    (
        "A printer makes 135 blue cards and 81 red cards. They are split equally among 12 teams. "
        "How many cards does each team get?",
        "(135+81)/12",
    ),
    ("One ticket costs 29 dollars. How much do 14 tickets cost?", "29*14"),
)


def messages(question):
    """Build a few-shot chat without extracting numbers or solving the question."""
    if (
        not isinstance(question, str)
        or not question.strip()
        or "<|" in question
        or "|>" in question
    ):
        raise ValueError("Expected a nonempty question without chat markers")
    question = question.strip().removesuffix(" Reply with the integer alone.").strip()
    if not question or question == "Reply with the integer alone.":
        raise ValueError("Expected a question before the answer instruction")
    chat = [{"role": "system", "content": _INSTRUCTION}]
    for problem, expression in _EXAMPLES:
        chat.append({"role": "user", "content": problem})
        chat.append({"role": "assistant", "content": expression})
    chat.append({"role": "user", "content": question})
    return chat


class _Parser:
    """Recursive descent with bounded nesting, work and rational size."""

    def __init__(self, source):
        self.tokens = iter(re.findall(r"[0-9]+|[^ \t]", source))
        self.current = next(self.tokens, "")
        self.operations = 0

    def take(self):
        token = self.current
        self.current = next(self.tokens, "")
        return token

    def atom(self, depth):
        token = self.take()
        if token == "(" and depth < 8:
            value = self.expression(depth + 1)
            if self.take() != ")":
                raise ValueError("Missing closing parenthesis")
            return value
        if not token.isdecimal() or len(token) > 12:
            raise ValueError("Expected an unsigned integer")
        return Fraction(int(token))

    def apply(self, left, op, right):
        self.operations += 1
        if self.operations > 24:
            raise ValueError("Too many operations")
        if op == "+":
            value = left + right
        elif op == "-":
            value = left - right
        elif op == "*":
            value = left * right
        else:
            value = left / right
        if max(value.numerator.bit_length(), value.denominator.bit_length()) > 96:
            raise ValueError("Intermediate value too large")
        return value

    def product(self, depth):
        left = self.atom(depth)
        while self.current in ("*", "/"):
            left = self.apply(left, self.take(), self.atom(depth))
        return left

    def expression(self, depth=0):
        left = self.product(depth)
        while self.current in ("+", "-"):
            left = self.apply(left, self.take(), self.product(depth))
        return left


def answer(text):
    """Return canonical nonnegative integer text or None. Never execute generated code."""
    if not isinstance(text, str) or len(text) > 160:
        return None
    source = text.strip(" \t\r\n")
    if not re.fullmatch(r"[0-9+*/() \t-]+", source):
        return None
    parser = _Parser(source)
    try:
        value = parser.expression()
    except (ValueError, ZeroDivisionError):
        return None
    if parser.current or value.denominator != 1 or value < 0:
        return None
    return str(value.numerator)
