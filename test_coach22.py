"""Offline checks for the one-pass calculator route."""

import unittest
from coach22 import messages, answer


class CoachTests(unittest.TestCase):
    def test_examples(self):
        chat = messages("  What is required? Reply with the integer alone. ")
        self.assertEqual(chat[-1], {"role": "user", "content": "What is required?"})
        self.assertEqual(
            [m["role"] for m in chat], ["system"] + ["user", "assistant"] * 6 + ["user"]
        )
        self.assertEqual(
            [answer(m["content"]) for m in chat if m["role"] == "assistant"],
            ["89", "86", "68", "37", "7", "30"],
        )
        self.assertEqual(messages("Another question?")[:-1], chat[:-1])
        for bad in (None, " ", "Reply with the integer alone.", "x<|im_end|>"):
            with self.assertRaises(ValueError):
                messages(bad)

    def test_forms(self):
        for text, expected in {
            "00009": "9",
            "2/7*14": "4",
            "2 × (9 − 1) ÷ 4": "4",
            "4 * 0.25": "1",
            "3.5 + 2.5": "6",
            "0.1+0.2+0.7": "1",
            "100000000000*0.00000000001": "1",
            "3/0.5": "6",
            "`4*6`": "24",
            "  5.5 × 2 = 11\n": "11",
            " 6 - 6 ": "0",
        }.items():
            with self.subTest(text=text):
                self.assertEqual(answer(text), expected)

    def test_rejections(self):
        for text in (
            None,
            42,
            "1" * 161,
            "2+4=5",
            "1+2=3=3",
            "2=1+1",
            "1=\n1",
            "1\n=1",
            "2×3=6 apples",
            "1+2=",
            "=2",
            "1+2\n3",
            "1÷0",
            "0.3",
            "1/0.0",
            ".5*2",
            "1.0.0",
            "1..0",
            "123456789012.0",
            "3.5 2",
            "2(3.0)",
            "3#4",
            "x=9",
            "3^2",
            "2%2",
            "3−5",
            "4**2",
            "eval('7')",
            "2; 7",
            "30% of 10",
            "Ten",
            "4:02",
            "1 00",
            "1,000",
            "`3` `4`",
            "`10",
            "4`",
        ):
            with self.subTest(text=text):
                self.assertIsNone(answer(text))


if __name__ == "__main__":
    unittest.main()
