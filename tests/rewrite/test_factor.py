import unittest

from check_factor import ARMS, ORDERS, compare
from test_wave import sample


def fixture():
    rows = []
    for block, order in enumerate(ORDERS, 1):
        for arm in order:
            controller, policy = ARMS[arm].split("-")
            warm = policy == "warm"
            r = sample(controller)
            stats = dict(hit=71, miss=4, stale=3, prepared=74, failed=0, cut=0) if warm else {}
            r.update(block=block, authenticated=75, accepts=78 if warm else 75,
                     outbound=dict(layer="hysteria", direct=False, digest="a"*64, exit_rtt_ms=40,
                                   brutal_mbps=60, soak=0, reserve=policy, stats=stats,
                                   meter="mapped" if warm else "stock", group="recovery" if warm else None))
            for entry in r["fresh"]:
                entry[1] += [750, 500, 250, 0][arm]*10**6
            rows.append(r)
    return rows


class Factor(unittest.TestCase):
    def test_rotating_controls(self):
        x = compare(fixture(), "step", "a"*64)
        self.assertEqual(x["arms"]["rapid-warm"]["accepts"], 234)
        self.assertEqual(x["arms"]["rapid-warm"]["hits"], 213)
        self.assertEqual(x["arms"]["stock-stock"]["over_500"], 216)
        for group in x["contrasts"]:
            self.assertEqual(group["stock-stock to rapid-warm"]["p95_reduction_pct"], 75)
            self.assertEqual(group["rapid-stock to rapid-warm"]["p95_saved_ms"], 250)

    def test_fail_closed(self):
        for key, value in (("accepts", 75), ("authenticated", 74), ("block", 3),
                           ("control", "rapid"), ("digest", "b"*64), ("changes", [])):
            rows = fixture()
            rows[1][key] = value
            with self.assertRaises(ValueError):
                compare(rows, "step", "a"*64)
        for key in ("hit", "stale", "prepared", "failed", "miss"):
            rows = fixture()
            rows[1]["outbound"]["stats"][key] += 1
            with self.assertRaises(ValueError):
                compare(rows, "step", "a"*64)
        for p in ("weak", "steady", "fixed"):
            with self.assertRaises(ValueError):
                compare(fixture(), p, "a"*64)
