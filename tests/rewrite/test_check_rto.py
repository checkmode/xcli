import unittest
from unittest.mock import patch

import benchmark_forward
from check_rto import EVENTS, verify


def fixture():
    result = []
    for seed, arm in zip((17, 17, 43, 43, 77, 77), (0, 1, 1, 0, 0, 1)):
        resources = {name: dict(cpu=0, rss_kib=10) for name in ("client", "nginx", "core")}
        samples = [dict(seq=i, ms=500 if i <= 8 else 141, lag_ms=0, carriers=[1],
                        timers=dict(up=[10 if arm else 24], down=[26]),
                        events=dict.fromkeys(EVENTS, 0)) for i in range(1, 109)]
        result.append(dict(direction="up", seed=seed, floor_us=arm*60000, frequency=4,
                           early=True, mux=1, hz=100, edge_loss="3%", throttles=0,
                           samples=samples, resources=[resources, resources]))
    return result


class Timers(unittest.TestCase):
    def test_timer_field_and_direction(self):
        with patch("benchmark_forward.Path.read_text", return_value=(
            "header\n 1: 0100007F:4BF3 0100007F:1234 01 a b c d e 99 4 0 26 4 27 3 -1\n"
            " 2: 0100007F:1234 0100007F:4BF3 01 a b c d e 98 5 0 10 4 27 3 -1\n"
        )):
            self.assertEqual(benchmark_forward.socket_timers(), dict(up=[10], down=[26]))

    def test_exclude_warmup_and_count_probe_windows(self):
        rows = fixture()
        last = rows[0]["samples"][-1]
        last["ms"] = 400
        last["events"]["TCPLossProbes"] = 2
        pooled = verify(rows, "up")["pooled"][0]
        self.assertEqual(pooled["n"], 300)
        self.assertEqual(pooled["p99"], 141)
        self.assertEqual(pooled["slow_with_probe"], 1)
        self.assertEqual(pooled["over350"], 1)

    def test_reject_corrupt_evidence(self):
        for change in (
            lambda r: r.pop(),
            lambda r: r[1].update(seed=43),
            lambda r: r[0]["samples"][1].update(carriers=[2]),
            lambda r: r[0]["samples"][1]["events"].update(TCPTimeouts=-1),
            lambda r: r[1].update(samples=r[0]["samples"]),
            lambda r: [s["timers"].update(down=[10]) for s in r[1]["samples"]],
        ):
            rows = fixture()
            change(rows)
            with self.assertRaises(ValueError):
                verify(rows, "up")
