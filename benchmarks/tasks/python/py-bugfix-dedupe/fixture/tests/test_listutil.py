import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from listutil import dedupe


class DedupeTests(unittest.TestCase):
    def test_order_kept(self):
        self.assertEqual(dedupe([3, 1, 3, 2, 1]), [3, 1, 2])

    def test_strings(self):
        self.assertEqual(dedupe(["b", "a", "b"]), ["b", "a"])

    def test_empty(self):
        self.assertEqual(dedupe([]), [])
