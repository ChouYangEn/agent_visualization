import unittest

from calc import average, percent


class CalcTest(unittest.TestCase):
    def test_average(self):
        self.assertEqual(average([1, 2, 3]), 2.0)

    def test_average_empty(self):
        self.assertEqual(average([]), 0.0)

    def test_percent(self):
        self.assertEqual(percent(1, 2), 50.0)

    def test_percent_zero_total(self):
        self.assertEqual(percent(1, 0), 0.0)


if __name__ == "__main__":
    unittest.main()
