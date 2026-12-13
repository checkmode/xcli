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

    def test_last_open_before_change(self):
        from check_ledger import transitions
        row = samples()[0]
        row["fresh"][47][1] = row["fresh"][47][0]+300_000_000
        row["fresh"][15][1] = row["fresh"][15][0]+10_000_000
        result = transitions([row])
        self.assertEqual(result["25@48"]["over_245"], 1)
        self.assertEqual(result["25@48"]["across"], 1)
        self.assertEqual(result["35@16"]["across"], 0)
        self.assertEqual(result["other"]["count"], 68)

    def test_bounded_triplets(self):
        rows = samples()
        for row in rows:
            row["control"] = {"stock": "rapid", "rapid": "ledger", "ledger": "bounded"}[row["control"]]
        result = compare(rows, "bounded-step", "a"*64)
        self.assertEqual(result["arms"]["bounded"]["transitions"]["25@48"]["count"], 3)
        self.assertEqual(set(result["contrasts"][0]), {"rapid", "ledger"})
        for bad in ("step", "bounded-fixed", "bounded-narrow"):
            with self.assertRaises(ValueError):
                compare(rows, bad, "a"*64)

    def test_direct_sender_pairs(self):
        rows = samples()[:6]
        for row, sender in zip(rows, "stock bounded bounded stock stock bounded".split()):
            row.update(control=sender, access_rtt_ms=40)
            row["trace"][-1][2:] = [0, NOMINAL, NOMINAL, 0]
            for event in row["events"]:
                event["beats"] = [[a, a+81_000_000] for a, _ in event["beats"]]
        result = compare(rows, "paired-step", "a"*64)
        self.assertEqual([c["stock"]["p95_reduction_pct"] for c in result["contrasts"]], [0]*3)
        for bad in (rows[:-1], rows[::-1], rows[:2]*3):
            with self.assertRaises(ValueError):
                compare(bad, "paired-step", "a"*64)
        with self.assertRaises(ValueError):
            compare(rows, "paired-steady", "a"*64)

    def test_pending_pairs(self):
        from check_ledger import JOIN_ORDER, join_comparison
        rows = samples()[:6]
        for row, policy in zip(rows, JOIN_ORDER):
            row.update(control="bounded", access_rtt_ms=40)
            row["outbound"]["group"] = policy
            if policy == "join":
                row["fresh"][0][1] -= 60_000_000
            for event in row["events"]:
                event["beats"] = [[a, a+81_000_000] for a, _ in event["beats"]]
        report = join_comparison(rows, "join-40", "a"*64)
        self.assertEqual([p["saved_ms"] for p in report["pairs"]], [60]*3)
        for bad in (rows[:-1], rows[::-1]):
            with self.assertRaises(ValueError):
                join_comparison(bad, "join-40", "a"*64)
        with self.assertRaises(ValueError):
            join_comparison(rows, "join-20", "a"*64)

    def test_arrival_controls(self):
        from check_ledger import ARRIVALS, JOIN_ORDER, join_comparison
        for mode, (rtt, offset) in ARRIVALS.items():
            rows = samples()[:6]
            for row, policy in zip(rows, JOIN_ORDER):
                row.update(control="bounded", access_rtt_ms=40, exit_rtt_ms=rtt, first_probe_us=offset)
                row["outbound"].update(group=policy, exit_rtt_ms=rtt)
                row["fresh"][0] = [offset*1000, offset*1000+180_000_000]
                for event in row["events"]:
                    event["beats"] = [[a, a+(rtt+41)*10**6] for a, _ in event["beats"]]
            result = join_comparison(rows, mode, "a"*64)
            self.assertEqual(result["arms"]["join"]["probes"], [180]*3)
            rows[0]["fresh"][0][0] += 6_000_000
            with self.assertRaises(ValueError):
                join_comparison(rows, mode, "a"*64)
            rows[0]["fresh"][0][0] -= 6_000_000
            rows[0]["outbound"]["exit_rtt_ms"] = 60
            with self.assertRaises(ValueError):
                join_comparison(rows, mode, "a"*64)

    def test_access_rtt(self):
        for delay in (20, 60):
            rows = samples()
            for row in rows:
                row["control"] = {"stock": "rapid", "rapid": "ledger", "ledger": "bounded"}[row["control"]]
                row["access_rtt_ms"] = delay
                for event in row["events"]:
                    event["beats"] = [[a, a+(delay+41)*10**6] for a, _ in event["beats"]]
            mode = f"bounded-rtt{delay}"
            compare(rows, mode, "a"*64)
            with self.assertRaises(ValueError):
                compare(rows, "bounded-step", "a"*64)
            rows[-1]["access_rtt_ms"] = 40
            with self.assertRaises(ValueError):
                compare(rows, mode, "a"*64)
            rows[-1]["access_rtt_ms"] = delay
            event = rows[-1]["events"][-1]
            event["beats"] = [[a, a+80*10**6] for a, _ in event["beats"]]
            with self.assertRaises(ValueError):
                compare(rows, mode, "a"*64)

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


class Stage(unittest.TestCase):
    def test_steady_progress_excludes_startup_and_ack(self):
        from check_bounded_stage import upload_gaps
        points = [0, 150_000_000] + [400_000_000+i*20_000_000 for i in range(256)] + [6_000_000_000]
        rows = [dict(events=[{}, dict(streams=[points])])]
        self.assertEqual(upload_gaps(rows)["peak_ms"], [20])
        for i in range(66, 258):
            points[i] += 110_000_000
        result = upload_gaps(rows)
        self.assertEqual(result["over_100_ms"], 1)
        self.assertEqual(result["first_16_mib_ms"], 1660)
        self.assertEqual(result["last_48_mib_ms"], 3950)

    def test_exact_threshold_in_every_pair(self):
        from check_bounded_stage import repeated_gain
        rows = samples()[:6]
        for row, sender in zip(rows, "stock bounded bounded stock stock bounded".split()):
            row["control"] = sender
            duration = 70_000_000 if sender == "bounded" else 100_000_000
            row["fresh"] = [[a, a+duration] for a, _ in row["fresh"]]
            row["events"][0]["streams"][0][-1] = 2_000_000_000 if sender == "bounded" else 3_000_000_000
        report = repeated_gain(rows)
        self.assertTrue(report["p95_reduced_30"])
        self.assertTrue(report["d_increased_50"])
        self.assertFalse(report["u_increased_50"])
        rows[5]["events"][0]["streams"][0][-1] += 1
        for pair in rows[5]["fresh"][-4:]:
            pair[1] += 1
        report = repeated_gain(rows)
        self.assertFalse(report["p95_reduced_30"])
        self.assertFalse(report["d_increased_50"])
        with self.assertRaises(ValueError):
            repeated_gain(rows[:4])


class Upload(unittest.TestCase):
    @staticmethod
    def rows():
        from check_upload import ORDER
        rows = samples()[:6]
        for i, (row, window) in enumerate(zip(rows, ORDER)):
            row.update(control="bounded", access_rtt_ms=40)
            for event in row["events"]:
                event["beats"] = [[a, a+81_000_000] for a, _ in event["beats"]]
            times = row["events"][1]["streams"][0]
            for j in range(34, 258):
                times[j] += 200_000_000
            row["upload"] = dict(window_mib=window, **{
                key: [t-delay*10**6 for t in times[2:-1]]
                for key, delay in (("app", 35), ("ingress", 25), ("egress", 20))})
        return rows

    def test_correlate_without_relabeling_client(self):
        from check_upload import compare
        rows = self.rows()
        result = compare(rows, "upload-step", "a"*64)
        self.assertEqual(result["arms"]["8"]["ingress_also_paused"], 3)
        for row in rows:
            row["upload"]["phases"] = [["ready", -21*10**9], ["enter", 1270*10**6],
                                       ["drained", 1310*10**6], ["leave", 1510*10**6]]
        with self.assertRaises(ValueError):
            compare(rows, "upload-step", "a"*64)
        result = compare(rows, "probes-step", "a"*64)
        gap, = result["runs"][0]["progress"]["gaps"]
        self.assertTrue(gap["inside_probe"])
        self.assertEqual(gap["after_chunk"], 32)
        rows[0]["upload"]["phases"].pop()
        result = compare(rows, "probes-step", "a"*64)
        self.assertFalse(result["runs"][0]["progress"]["gaps"][0]["inside_probe"])

    def test_invalid_upload_data(self):
        from check_upload import compare, probe_intervals
        for key, value in (("window_mib", 2), ("ingress", []), ("egress", [1]*256),
                           ("app", [6*10**9]*256)):
            rows = self.rows()
            rows[0]["upload"][key] = value
            with self.assertRaises(ValueError):
                compare(rows, "upload-step", "a"*64)
        for events in ([], [["ready", 1]], [["ready", -21*10**9], ["leave", 123]]):
            with self.assertRaises(ValueError):
                probe_intervals(events)
