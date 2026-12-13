import unittest

from build_reserve import render
from check_dial import ORDER, compare
from demand_schedule import group_schedule, schedule
from test_check_rto_load import trial

DIGEST = "a"*64


def native(arm, seconds):
    row = trial(17, False)
    row.update(reserve=arm, fixture_cpu=0.2, fixture_peak_kib=31000,
               edge_loss="0%", digest=DIGEST, exit_rtt_ms=40,
               elapsed=seconds, soak=1800 if seconds == 1800 else 0)
    n = 4*seconds
    row["samples"] = [dict(seq=i+1, op="e", ms=250, ttfb_ms=160 if arm == "warm" else 240,
                           lag_ms=1) for i in range(n)]
    row["heartbeat_ms"] = [80]*seconds
    row["bulk"] = [dict(seq=i*20+1, op="du"[i%2], ms=600, lag_ms=1) for i in range(n//20)]
    row["resources"] = [row["resources"][0]]*(n//20+1)
    count = n+n//20+1
    row["stats"] = {} if arm == "stock" else dict(
        hit=count-1, miss=1, stale=0, prepared=count, failed=0, cut=0)
    return row


class DialTrial(unittest.TestCase):
    def test_pinned_sources(self):
        for name in ("client.go", "protocol.go"):
            with self.assertRaises(ValueError):
                render(name, b"unrecognized")

    def test_full_soak_first_byte(self):
        rows = [native(arm, 1800) for arm in ORDER[:2]]
        self.assertEqual(compare(rows, "soak", DIGEST)["p95_reduction_pct"], [33.33])
        with self.assertRaises(ValueError):
            compare(rows, "soak", "b"*64)
        rows[0]["samples"][0]["ttfb_ms"] = 251
        with self.assertRaises(ValueError):
            compare(rows, "soak", DIGEST)
        rows[0]["samples"][0]["ttfb_ms"] = 240
        rows[1]["heartbeat_ms"].pop()
        with self.assertRaises(ValueError):
            compare(rows, "soak", DIGEST)

    def test_loss_label_must_match(self):
        rows = [native(a, 30) for a in ORDER]
        with self.assertRaises(ValueError):
            compare(rows, "weak", DIGEST)
        for r in rows:
            r["edge_loss"] = "0.25%"
        compare(rows, "weak", DIGEST)

    def test_reject_short_soak(self):
        with self.assertRaises(ValueError):
            compare([native(a, 30) for a in ORDER[:2]], "soak", DIGEST)

    def patterns(self, policies, grouped=False):
        rows = []
        for i, policy in enumerate(policies):
            seed = (17, 43, 77)[i//3]
            stages = (group_schedule if grouped else schedule)(seed)
            points, snapshots = [], []
            for label, end, times in stages:
                for t in times:
                    points.append(dict(seq=len(points)+1, offset_s=t, ttfb_ms=230, ms=240, lag_ms=0, op="e"))
                n = len(points)
                stats = dict(hit=0, miss=n, prepared=n, stale=n, failed=0, cut=0)
                snapshots.append(dict(phase=label, stats=stats))
            rows.append(dict(demand=policy, pattern=seed, digest=DIGEST, meter="mapped",
                             layer="hysteria", direct=False, exit_rtt_ms=40, brutal_mbps=60,
                             reserve="warm", edge_loss="0%", throttles=0, soak=0,
                             samples=points, elapsed=end, stats=stats.copy(), snapshots=snapshots))
            if grouped:
                snapshot = {key: dict(cpu=0.1, rss_kib=32000, fds=8) for key in ("client", "core")}
                rows[-1].update(group=policy, demand="off", resources=[snapshot]*5)
        return rows

    def test_group_schedule_validation(self):
        rows = self.patterns("single eager adaptive adaptive single eager eager adaptive single".split(), True)
        summary = compare(rows, "hy2-group", DIGEST)
        self.assertEqual(summary[0]["phases"]["idle"]["events"]["miss"], 32)
        with self.assertRaises(ValueError):
            compare(rows[:-1], "hy2-group", DIGEST)
        rows[0]["samples"][0]["offset_s"] += 0.05
        with self.assertRaises(ValueError):
            compare(rows, "hy2-group", DIGEST)

    def test_predict_schedule_validation(self):
        rows = self.patterns("eager adaptive predict predict eager adaptive adaptive predict eager".split())
        summary = compare(rows, "hy2-predict", DIGEST)
        self.assertEqual(summary[0]["total_dials"], 196)
        self.assertEqual(summary[0]["phases"]["sparse"]["events"]["stale"], 10)
        rows[1]["stats"]["stale"] -= 1
        with self.assertRaises(ValueError):
            compare(rows, "hy2-predict", DIGEST)
        rows[1]["stats"]["stale"] += 1
        rows[1]["samples"][1]["offset_s"] += 0.1
        with self.assertRaises(ValueError):
            compare(rows, "hy2-predict", DIGEST)

    def test_meter_scope_and_counters(self):
        rows = []
        for m in ("stock", "append", "mapped", "mapped", "stock", "append", "append", "mapped", "stock"):
            r = native("stock" if m == "stock" else "warm", 30)
            r.update(meter=m, layer="hysteria", direct=False, mux=0, early=False, brutal_mbps=60)
            r["resources"] = [
                {n: dict(x[n], write_calls=10*i, write_bytes=200*i) for n in ("client", "core")}
                for i, x in enumerate(r["resources"])]
            rows.append(r)
        result = compare(rows, "hy2-meter", DIGEST)
        self.assertEqual(result["results"][1]["io"]["core"]["write_calls"], 60)
        self.assertEqual(result["p95_reduction_pct"][1]["mapped"], 33.33)
        self.assertEqual(result["results"][1]["starts"]["together"]["n"], 6)
        self.assertEqual(result["results"][1]["starts"]["separate"]["n"], 114)
        groups = [dict(rows[2], group="single" if c == "s" else "adaptive") for c in "saassa"]
        compare(groups, "hy2-group-pairs", DIGEST)
        for mode in ("hy2-group-weak", "hy2-group-soak"):
            with self.assertRaises(ValueError):
                compare(groups[:1] if mode.endswith("soak") else groups, mode, DIGEST)
        cuts = [dict(g, reserve="cut", stats=dict(g["stats"], cut=12, stale=12, hit=114, miss=13)) for g in groups]
        compare(cuts, "hy2-group-cut", DIGEST)
        cuts[1]["stats"]["cut"] = 9
        with self.assertRaises(ValueError):
            compare(cuts, "hy2-group-cut", DIGEST)
        groups[0]["group"] = "adaptive"
        with self.assertRaises(ValueError):
            compare(groups, "hy2-group-pairs", DIGEST)
        pair = [dict(rows[1], digest=c*64) for c in "abbaab"]
        digests = DIGEST + "," + "b"*64
        pair[1]["stats"] = dict(pair[1]["stats"], prepared=129)
        compare(pair, "hy2-overlap", digests)
        with self.assertRaises(ValueError):
            compare(pair[::-1], "hy2-overlap", digests)
        with self.assertRaises(ValueError):
            compare(rows, "hy2-soak", DIGEST)
        rows[2]["meter"] = "append"
        with self.assertRaises(ValueError):
            compare(rows, "hy2-meter", DIGEST)
        rows[2]["meter"] = "mapped"
        rows[1]["resources"][2]["core"]["write_calls"] = 0
        with self.assertRaises(ValueError):
            compare(rows, "hy2-meter", DIGEST)

    def test_plain_paths_and_direct_negative_control(self):
        rows = []
        for layer in ("hysteria", "reality", "websocket"):
            for arm in ORDER:
                r = native(arm, 30)
                r.update(layer=layer, direct=layer == "reality", mux=0, early=False,
                         brutal_mbps=60 if layer == "hysteria" else None)
                if layer == "reality":
                    r.update(exit_rtt_ms=0, stats={})
                if layer == "hysteria":
                    r["resources"] = [dict(client=x["client"], core=x["core"])
                                      for x in r["resources"]]
                rows.append(r)
        compare(rows, "paths", DIGEST)
        coupled = [dict(r, path_sender="rapid" if r["reserve"] == "warm" else "stock",
                        path_group="recovery" if r["reserve"] == "warm" else "off") for r in rows]
        compare(coupled, "combined-paths", DIGEST)
        with self.assertRaises(ValueError):
            compare(coupled, "paths", DIGEST)
        ledger = [dict(r, path_sender="ledger" if r["reserve"] == "warm" else "stock") for r in coupled]
        compare(ledger, "ledger-paths", DIGEST)
        bounded = [dict(r, path_sender="bounded" if r["reserve"] == "warm" else "stock") for r in coupled]
        compare(bounded, "bounded-paths", DIGEST)
        http = [dict(r, path_exit="http-auth", path_group="off", stats={}) for r in bounded[:6]]
        compare(http, "bounded-http", DIGEST)
        with self.assertRaises(ValueError):
            compare(bounded[:6], "bounded-http", DIGEST)
        with self.assertRaises(ValueError):
            compare(http + bounded[6:], "bounded-paths", DIGEST)
        http[1]["stats"] = rows[1]["stats"]
        with self.assertRaises(ValueError):
            compare(http, "bounded-http", DIGEST)
        with self.assertRaises(ValueError):
            compare(ledger, "bounded-paths", DIGEST)
        with self.assertRaises(ValueError):
            compare(ledger, "combined-paths", DIGEST)
        with self.assertRaises(ValueError):
            compare(coupled, "ledger-paths", DIGEST)
        coupled[7]["stats"] = rows[1]["stats"]
        with self.assertRaises(ValueError):
            compare(coupled, "combined-paths", DIGEST)
        coupled[7]["stats"] = {}
        coupled[1]["path_sender"] = "stock"
        with self.assertRaises(ValueError):
            compare(coupled, "combined-paths", DIGEST)
        rows[7]["stats"] = rows[1]["stats"]
        with self.assertRaises(ValueError):
            compare(rows, "paths", DIGEST)

    def test_burst_accounting(self):
        rows = [native(a, 30) for a in ORDER]
        for r in rows:
            r.update(samples=r["samples"][:60], elapsed=25, burst_cycles=10,
                     resources=[r["resources"][0]]*11)
            if r["stats"]:
                r["stats"].update(hit=56, miss=4, prepared=60)
        result = compare(rows, "burst", DIGEST, 4)
        self.assertEqual(result[1]["repeat_burst"]["p95"], 160)
        with self.assertRaises(ValueError):
            compare(rows, "burst", DIGEST, 1)
