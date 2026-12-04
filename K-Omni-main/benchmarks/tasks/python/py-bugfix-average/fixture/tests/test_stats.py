import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stats import average


class AverageTests(unittest.TestCase):
    def test_mean(self):
        self.assertEqual(average([2, 4, 6]), 4)

    def test_single(self):
        self.assertEqual(average([5]), 5)

    def test_empty(self):
        with self.assertRaises(ValueError):
            average([])


if __name__ == "__main__":
    unittest.main()
