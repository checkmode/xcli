import unittest

from build_reserve import render
from check_dial import ORDER, compare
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
