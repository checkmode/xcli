import unittest
from copy import deepcopy

from check_ledger import NOMINAL, ORDERS, compare
from test_factor import fixture


def samples():
    template = fixture()[2]
    rows = []
    for order in ORDERS:
        for sender in order:
            trace = [[(i-1)*100_000_000, (i+1)*500000, 0, NOMINAL, NOMINAL, 0] for i in range(162)]
            if sender == "ledger":
                trace[-1][2:4] = [12000, NOMINAL*5//4]
                trace[-1][-1] = 100_000_000
            rows.append(dict(deepcopy(template), control=sender, trace=trace, block=6, clock_drift_ns=0))
    return rows


class Ledger(unittest.TestCase):
    def test_triplets(self):
        data = compare(samples(), "step", "a"*64)
        self.assertEqual(data["arms"]["ledger"]["sender"]["premium_bytes"], 12000)
        self.assertEqual(len(data["contrasts"]), 3)
        self.assertEqual(data["contrasts"][2]["rapid"]["d"], 0)

    def test_invalid_trace(self):
        for arm, column, value in ((0, 0, 0), (0, 1, 0), (1, 2, 100), (1, 3, NOMINAL+1),
                                   (2, 3, NOMINAL*5//4+1), (2, 4, 0), (2, 5, 10**9+1), (0, 5, 1)):
            rows = samples()
            rows[arm]["trace"][-1][column] = value
            with self.assertRaises(ValueError):
                compare(rows, "step", "a"*64)

    def test_mismatch(self):
        for key, value in (("digest", "b"*64), ("trace", []), ("control", "ledger"),
                           ("clock_drift_ns", -5000000), ("block", 1)):
            rows = samples()
            rows[0][key] = value
            with self.assertRaises(ValueError):
                compare(rows, "step", "a"*64)
        rows = samples()
        for row in rows:
            row["compensation"] = False
        with self.assertRaises(ValueError):
            compare(rows, "fixed", "a"*64)
        with self.assertRaises(ValueError):
            compare(rows[:-1], "step", "a"*64)
