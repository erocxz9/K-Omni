import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import parse_line


class ParseTests(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(parse_line("name = omni"), ("name", "omni"))

    def test_value_with_equals(self):
        self.assertEqual(parse_line("query = a=1&b=2"), ("query", "a=1&b=2"))


if __name__ == "__main__":
    unittest.main()
