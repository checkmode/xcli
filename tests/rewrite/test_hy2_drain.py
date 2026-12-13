import unittest

from check_hy2_drain import queue
from test_hy2_cycles import series


class Queue(unittest.TestCase):
    def test_attribution(self):
        row = series()[0]
        row["bins"] = [[k, 40000, 2000, 0] for k in range(2400)]
        for k in (104, 149, 150):
            row["bins"][k][2:] = [104990, 1]
        result = queue(row)
        first = result["cuts"][0]
        self.assertEqual(first["first60_mbps"], 32)
        self.assertEqual(first["peak_ms"], 104.99)
        self.assertEqual(first["high_bins"], 2)
        self.assertEqual(first["drops"], 2)
        self.assertEqual(first["first_high_ms"], 40)
        self.assertEqual(result["loss_bins"][-1], [1500, 1])
        row["bins"][0][2] = 105001
        with self.assertRaises(ValueError):
            queue(row)

    def test_accounting(self):
        row = series()[0]
        row["bins"] = [[k, 40000, 2000, 0] for k in range(2400)]
        with self.assertRaises(ValueError):
            queue(row)
        row["drops"][1] = 0
        queue(row)
        row["bins"][10][0] = 9
        with self.assertRaises(ValueError):
            queue(row)


if __name__ == "__main__":
    unittest.main()
