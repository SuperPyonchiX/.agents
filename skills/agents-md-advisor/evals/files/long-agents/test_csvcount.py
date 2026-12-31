import os
import tempfile
import unittest

from csvcount import count


class CountTest(unittest.TestCase):
    def test_rows_and_columns(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.csv")
            with open(path, "w", encoding="utf-8") as f:
                f.write("a,b\n1,2\n")
            self.assertEqual(count(path), (2, 2))


if __name__ == "__main__":
    unittest.main()
