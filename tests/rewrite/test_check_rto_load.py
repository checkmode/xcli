import unittest

from check_rto_load import EVENTS, verify


def trial(seed, tuned):
    def point(seq, op):
        return dict(seq=seq, ms=150, lag_ms=1, op=op)

    return dict(
        profile="mixed", seed=seed, floor_us=60000 if tuned else 0,
        frequency=4, mux=1, early=True, edge_loss="1%", hz=100, throttles=0, elapsed=30,
        bytes_per_transfer=1048576, heartbeat_ms=[60]*30,
        samples=[point(i+1, "e") for i in range(120)],
        bulk=[point(i*20+1, "du"[i%2]) for i in range(6)],
        events=dict.fromkeys(EVENTS, 0),
        timers=[dict(up=[24, 10 if tuned else 24], down=[26, 26]) for _ in range(6)],
        resources=[{n: dict(cpu=i/10, rss_kib=1024, fds=4)
                    for n in ("core", "client", "nginx")} for i in range(7)],
    )


def fixture():
    return [trial(seed, arm) for seed, arm in zip((17, 17, 43, 43, 77, 77), (0, 1, 1, 0, 0, 1))]


class MixedTimers(unittest.TestCase):
    def test_pooling(self):
        rows = fixture()
        rows[0]["bulk"][0]["ms"] = 300
        result = verify(rows, "mixed")["pooled"]
        self.assertEqual(result["A"]["n"], 360)
        self.assertEqual(result["B"]["scheduled_ms"]["p99"], 151)
        self.assertEqual(result["A"]["mbps"], dict(d=50.332, u=55.924))
        self.assertEqual(result["B"]["cpu_s"], 5.4)

    def test_paired_needs_downstream_change(self):
        rows = fixture()
        for r in rows:
            r["profile"] = "paired"
        with self.assertRaises(ValueError):
            verify(rows, "paired")
        for r in rows:
            if r["floor_us"]:
                for snapshot in r["timers"]:
                    snapshot["down"] = [14, 14]
        verify(rows, "paired")

    def test_reject_incomplete_or_confounded(self):
        for change in (
            lambda r: r["samples"].pop(),
            lambda r: r["heartbeat_ms"].pop(),
            lambda r: r["bulk"][0].update(op="u"),
            lambda r: r["events"].update(RetransSegs=-1),
            lambda r: r.update(throttles=1),
            lambda r: r.update(floor_us=0),
            lambda r: r["timers"][0].update(down=[12]),
            lambda r: r.update(timers=[dict(up=[10], down=[25])]*6),
        ):
            rows = fixture()
            change(rows[1])
            with self.assertRaises(ValueError):
                verify(rows, "mixed")
