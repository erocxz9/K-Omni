import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import dates


class LeapTests(unittest.TestCase):
    def test_common(self):
        self.assertTrue(dates.is_leap_year(2024))
        self.assertFalse(dates.is_leap_year(2023))

    def test_centuries(self):
        self.assertFalse(dates.is_leap_year(1900))
        self.assertTrue(dates.is_leap_year(2000))
