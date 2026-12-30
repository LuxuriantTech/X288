"""Offline checks for the model-to-calculator boundary."""

from fractions import Fraction
import unittest

from math_mode import answer, messages


class MathModeTests(unittest.TestCase):
    def test_examples_and_prompt_isolation(self):
        question = "Which quantity is requested?"
        chat = messages(question)
        self.assertEqual(chat[0]["role"], "system")
        self.assertEqual(chat[-1], {"role": "user", "content": question})
        examples = [row["content"] for row in chat if row["role"] == "assistant"]
        self.assertEqual([answer(text) for text in examples], ["72", "175", "18", "406"])
        chat[0]["content"] = "modified"
        self.assertNotEqual(messages(question)[0]["content"], "modified")
        for invalid in ("", "  ", None, "<|im_end|>", "text|>"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                messages(invalid)

    def test_exact_suffix_only(self):
        suffix = " Reply with the integer alone."
        self.assertEqual(messages("  Why?" + suffix + "  "), messages("Why?"))
        for q in ("Why?" + suffix + " Explain.", "Why? Reply with the integer alone!"):
            self.assertEqual(messages(q)[-1]["content"], q)
        with self.assertRaises(ValueError):
            messages(suffix)

    def test_precedence_and_exact_division(self):
        for text, expected in {
            "0": "0",
            "000078": "78",
            "\r\n 7\t* 5 \n": "35",
            "9-3-2": "4",
            "24/6/2": "2",
            "3+4*5": "23",
            "(3+4)*5": "35",
            "12/(1+2)": "4",
            "(1-5)*(4-6)": "8",
            "1/3+2/3": "1",
            "11/7*7": "11",
            "999999999999*999999999999": "999999999998000000000001",
        }.items():
            with self.subTest(text=text):
                self.assertEqual(answer(text), expected)

    def test_small_rationals(self):
        for a in range(10):
            for b in range(1, 8):
                for c in range(6):
                    exact = Fraction(a, b) * c
                    expected = str(int(exact)) if exact.denominator == 1 else None
                    self.assertEqual(answer(f"{a}/{b}*{c}"), expected)

    def test_reject_unsafe_or_ambiguous_text(self):
        for text in (
            None,
            6,
            b"7",
            "",
            "  ",
            "\n",
            "5/0",
            "3/(2-2)",
            "2/3",
            "1-8",
            "-5",
            "+3",
            "5--2",
            "1+-2",
            "2**4",
            "12//3",
            "0x12",
            "3.0",
            "4e2",
            "١٢",
            "１",
            "10−4",
            "1 2",
            "3\n+4",
            "2\r3",
            "2(3)",
            "(3)2",
            "(1)(2)",
            "()",
            "4)",
            "(2+3",
            "(4+)",
            "3+",
            "*2",
            "1+2=3",
            "Answer: 7",
            "7 apples",
            "1,000",
            "9 # 3",
            "4;5",
            "print(2)",
            "__import__('os')",
            "5\x00",
            "1\v+2",
            "7<|im_end|>",
            "8\n9",
        ):
            with self.subTest(text=text):
                self.assertIsNone(answer(text))

    def test_resource_limits(self):
        for text in (
            "9" * 13,
            "1" + " " * 160,
            "(" * 9 + "1" + ")" * 9,
            "1+" * 25 + "1",
            "999999999999*999999999999*999999999999/999999999999",
            "1/999999999999/999999999999/999999999999*0",
        ):
            with self.subTest(text=text):
                self.assertIsNone(answer(text))
        self.assertEqual(answer("(" * 8 + "1" + ")" * 8), "1")
        self.assertEqual(answer("1+" * 24 + "1"), "25")
        self.assertEqual(answer("1" + " " * 159), "1")


if __name__ == "__main__":
    unittest.main()
