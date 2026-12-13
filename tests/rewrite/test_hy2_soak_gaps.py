import unittest

from check_hy2_soak_gaps import compare
from test_hy2_scoped_soak import fixture


def series(mode):
    rows = fixture(mode)
    for i, w in enumerate(rows[1:-1]):
        offset = (i + 60 * int(mode == "bounded")) / 10000
        w.update(sent=[offset + j / 200 for j in range(194)],
                 received=[offset + j / 100 + 0.02 for j in range(193)])
    return rows


class Gaps(unittest.TestCase):
    def test_block_mapping_and_matched_outlier(self):
        a, b = series("stock"), series("bounded")
        w = b[4]
        w["received"] = [t + 0.25 * (j >= 20) for j, t in enumerate(w["received"])]
        w["lag99"] = 6
        result = compare(a, b)
        self.assertEqual(result["treatment"]["stalls"], [(3, 20, 260, 365, False)])
        self.assertEqual(result["treatment_timing"]["stalls"], [])
        self.assertEqual(result["stock_timing"]["count"], 59)

    def test_reject_foreign_replay_or_truncation(self):
        a, b = series("stock"), series("bounded")
        with self.assertRaises(ValueError):
            compare(a, b[:-1])
        b[3]["sent"] = a[2]["sent"]
        with self.assertRaises(ValueError):
            compare(a, b)
        b = series("bounded")
        b[0]["hashes"][1] = "4" * 64
        with self.assertRaises(ValueError):
            compare(a, b)


if __name__ == "__main__":
    unittest.main()
