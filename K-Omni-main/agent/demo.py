"""A small project with failing tests, used for the scripted demo and the end-to-end test."""
from pathlib import Path

CALC = '''def add(a, b):
    return a - b


def multiply(a, b):
    return a * b


def average(numbers):
    return sum(numbers) / (len(numbers) + 1)
'''

TESTS = '''import unittest

from calc import add, average, multiply


class CalcTests(unittest.TestCase):
    def test_add(self):
        self.assertEqual(add(2, 3), 5)
        self.assertEqual(add(-1, 1), 0)

    def test_multiply(self):
        self.assertEqual(multiply(4, 5), 20)

    def test_average(self):
        self.assertEqual(average([2, 4, 6]), 4)
        self.assertEqual(average([10]), 10)


if __name__ == "__main__":
    unittest.main()
'''

DEMO_TASK = ("The tests in this project are failing. Find the cause in the code, fix it, "
             "and run the tests to confirm they pass.")


def create_demo_project(dest: str | Path) -> Path:
    root = Path(dest)
    root.mkdir(parents=True, exist_ok=True)
    (root / "calc.py").write_text(CALC, encoding="utf-8", newline="\n")
    (root / "test_calc.py").write_text(TESTS, encoding="utf-8", newline="\n")
    return root
