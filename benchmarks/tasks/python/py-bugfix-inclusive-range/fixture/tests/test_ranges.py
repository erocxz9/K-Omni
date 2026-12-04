import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ranges import inclusive_range


class RangeTests(unittest.TestCase):
    def test_includes_end(self):
        self.assertEqual(inclusive_range(1, 4), [1, 2, 3, 4])

    def test_single(self):
        self.assertEqual(inclusive_range(5, 5), [5])

    def test_empty_when_reversed(self):
        self.assertEqual(inclusive_range(3, 1), [])
