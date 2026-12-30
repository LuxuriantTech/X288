"""Single-pass English word problems with exact arithmetic and strict reply parsing."""

import re
import math_mode


_INSTRUCTION = (
    "Translate the question into one short calculator expression. "
    "Think silently about what is asked. Use only relevant quantities, in the requested units. "
    "Use + - * / and parentheses. Write percentages as fractions over 100. "
    "If rounding is needed, give the final whole number instead. "
    "Output one line only. No words, units, variables or equals sign."
)
_EXAMPLES = (
    (
        "A shop has 63 pens. It sells 18 and receives 4 boxes of 11. How many pens now?",
        "63-18+4*11",
    ),
    ("A concert runs from 09:47 to 11:13. How many minutes long is it?", "(11*60+13)-(9*60+47)"),
    (
        "A coat costs 85 dollars before a 20 percent discount. What is the new price?",
        "85*(100-20)/100",
    ),
    ("Rae owns 56 cards, 19 more than Leo. How many does Leo own?", "56-19"),
    (
        "A taxi charges 8 dollars plus 6 per mile. The fare was 50 dollars. How many miles?",
        "(50-8)/6",
    ),
    ("Nora shares 5 packs of 18 stickers equally among 3 friends. How many per friend?", "5*18/3"),
)
_SYMBOLS = str.maketrans({"×": "*", "÷": "/", "−": "-"})
_DECIMAL = re.compile(r"(?<![0-9.])([0-9]{1,12})\.([0-9]{1,11})(?![0-9.])")


def messages(question):
    """Use a fixed prompt for all questions, without interpreting the problem in code."""
    user = math_mode.messages(question)[-1]
    chat = [dict(role="system", content=_INSTRUCTION)]
    for problem, expression in _EXAMPLES:
        chat.append(dict(role="user", content=problem))
        chat.append(dict(role="assistant", content=expression))
    chat.append(user)
    return chat


def _fraction(match):
    whole, digits = match.groups()
    if len(whole) + len(digits) > 12:
        raise ValueError("Decimal literal too long")
    return f"({whole}{digits}/1{'0' * len(digits)})"


def answer(text):
    """Accept an exact calculation or a checked equality. The caller must enforce EOS."""
    if not isinstance(text, str) or len(text) > 160:
        return None
    line = text.strip(" \t\r\n").translate(_SYMBOLS)
    if "\n" in line or "\r" in line:
        return None
    if line.startswith("`") and line.endswith("`"):
        line = line[1:-1]
    parts = line.split("=")
    if len(parts) > 2:
        return None
    try:
        values = [math_mode.answer(_DECIMAL.sub(_fraction, part)) for part in parts]
    except ValueError:
        return None
    if len(parts) == 2 and (
        not re.fullmatch(r"[ \t]*[0-9]+[ \t]*", parts[1]) or values[0] != values[1]
    ):
        return None
    return values[0]
