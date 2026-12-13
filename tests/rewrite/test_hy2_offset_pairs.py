import unittest

from check_hy2_offset_pairs import pairs, plan, progress, summarize
from test_hy2_scoped_soak import fixture
from check_hy2_rate import recovery


def series():
    result = []
    for schedule in plan(42):
        group = []
        for offset, modes in schedule:
            for mode in modes:
                head, w, *_, end = fixture(mode)
                delta = (offset * 2 + int(mode == "stock")) / 100000
                head.update(windows=1, upload_offset=offset)
                w.update(marks=[v + delta for v in w["marks"]], bbr=None, minimum=[],
                         sent=[j / 100 for j in range(194)],
                         received=[j / 100 + delta for j in range(193)],
                         up=3 if mode == "stock" else 2.75)
                end.update(elapsed=30.1, replied=60)
                group.extend([head, w, end])
        result.append(group)
    return result


class OffsetPairs(unittest.TestCase):
    def test_balance(self):
        data = pairs(series(), 42)
        self.assertEqual([a["index"] for a, _ in data], list(range(7, 16)))
        self.assertEqual(progress(data[0][0]), [39, 79, 119, 159, 169, 179])
        result = summarize(data)
        self.assertEqual(result["sum_us"], -2250000)
        self.assertEqual(result["patterns"], 512)
        self.assertEqual(result["abs_sum_at_least_observed"], 2)
        self.assertEqual(result["bounded"]["uploads_over_2800ms"], [])

    def test_thresholds_exclude_post_completion(self):
        w = fixture("stock")[1]
        w["rates"] = [[t, 80000000, 40000000, 41000000, 2000000, 2500000, 4000000]
                      for t in (3.9, 4.1, 4.9)]
        w["rates"][-1][-1] = 5000000
        r = recovery(w)
        self.assertEqual(r["target30"], 100)
        self.assertIsNone(r["target36"])
        self.assertIsNone(r["delivery30"])
        w["rates"].reverse()
        with self.assertRaises(ValueError):
            recovery(w)

    def test_order_and_provenance(self):
        groups = series()
        for bad in (groups[::-1], groups[:2], [groups[0][:-1], *groups[1:]]):
            with self.assertRaises(ValueError):
                pairs(bad, 42)
        with self.assertRaises(ValueError):
            pairs(groups, 43)
        groups[0][1]["received"] = groups[1][1]["received"]
        with self.assertRaises(ValueError):
            pairs(groups, 42)


if __name__ == "__main__":
    unittest.main()
