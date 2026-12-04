import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import text_utils


class SlugifyTests(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(text_utils.slugify("Hello, World!"), "hello-world")

    def test_runs_and_edges(self):
        self.assertEqual(text_utils.slugify("  --OMNI   v1.0__beta-- "), "omni-v1-0-beta")

    def test_existing_function_kept(self):
        self.assertEqual(text_utils.shout("hi"), "HI!")


if __name__ == "__main__":
    unittest.main()
