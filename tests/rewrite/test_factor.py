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

    def test_endurance_exit_deltas(self):
        from check_factor import endurance
        from copy import deepcopy
        template = fixture()[2]
        rows = []
        for i in range(45):
            row = deepcopy(template)
            total = 1+74*(i+1)
            row.update(window=i, offset_ns=i*40*10**9, compensation=False, block=4,
                       authenticated=total, accepts=total+2*(i+1))
            row["outbound"]["stats"].update(hit=72*(i+1), miss=total-72*(i+1),
                                           stale=2*(i+1), prepared=74*(i+1))
            rows.append(row)
        result = endurance(rows, "soak-both", "a"*64)
        self.assertEqual(result["duration_s"], 1800)
        self.assertEqual(result["cumulative"]["accepts"], 3421)
        self.assertEqual(result["per_window_exit"][-1]["accepts"], 76)
        with self.assertRaises(ValueError):
            endurance(rows, "soak-rapid", "a"*64)
        with self.assertRaises(ValueError):
            endurance(rows[:-1], "soak-both", "a"*64)
        bad = deepcopy(rows)
        bad[1]["outbound"]["stats"].update(hit=71, miss=78, prepared=75)
        with self.assertRaises(ValueError):
            endurance(bad, "soak-both", "a"*64)

        from check_factor import continuous
        for r in rows:
            r.update(block=7, compensation=True, control="ledger")
        self.assertEqual(continuous(rows, "sustain-ledger", "a"*64)["windows"], 45)
        with self.assertRaises(ValueError):
            continuous(rows, "sustain-stock", "a"*64)
        from check_ledger import sustain
        with self.assertRaises(ValueError):
            sustain(rows, "sustain-bounded", "a"*64)
        for row in rows:
            row["control"] = "bounded"
        self.assertEqual(sustain(rows, "sustain-bounded", "a"*64)["windows"], 45)
        for admission in ("join", "cadence"):
            for row in rows:
                row["outbound"]["group"] = admission
            with self.assertRaises(ValueError):
                sustain(rows, "sustain-bounded", "a"*64)
            result = sustain(rows, "sustain-"+admission, "a"*64)
            self.assertEqual(len(result["probes"]), 45)
            self.assertEqual(result["repeated"][0]["p95"], 250)
            with self.assertRaises(ValueError):
                sustain(rows[:-1], "sustain-"+admission, "a"*64)
        for row in rows:
            row["outbound"]["group"] = "recovery"
        rows[-1]["compensation"] = False
        with self.assertRaises(ValueError):
            sustain(rows, "sustain-bounded", "a"*64)
        for row in rows:
            row["control"] = "ledger"
        with self.assertRaises(ValueError):
            continuous(rows, "sustain-ledger", "a"*64)

    def test_bursts_exclude_startup_from_after_idle(self):
        from check_factor import bursts, BURST_ORDER
        from copy import deepcopy
        template = fixture()[2]
        rows = []
        for group in BURST_ORDER:
            for i in range(3):
                row = deepcopy(template)
                total = 1+74*(i+1)
                row.update(window=i, offset_ns=i*40*10**9, compensation=False, block=5,
                           authenticated=total, accepts=total+i+1)
                row["outbound"]["group"] = group
                row["outbound"]["stats"].update(hit=70*(i+1), miss=total-70*(i+1),
                                               stale=i+1, prepared=71*(i+1))
                if i and group == "rebound":
                    row["fresh"][1][1] -= 90_000_000
                rows.append(row)
        result = bursts(rows, "rebound", "a"*64)
        self.assertEqual(result["arms"]["rebound"]["second_ms"]["p95"], 160)
        self.assertEqual(result["arms"]["recovery"]["slow"], 432)
        self.assertEqual(result["arms"]["rebound"]["slow"], 426)
        for bad in (rows[:-1], rows[::-1], rows[:3]+rows[:3]+rows[6:]):
            with self.assertRaises(ValueError):
                bursts(bad, "rebound", "a"*64)
