import unittest

from check_recovery import trial, gate


def make_trial(arm):
    rows = []
    for i in range(45):
        replaced = i % 3 == 0
        def sample(n):
            ws = replaced and 1 < n <= 131
            ok = not (replaced and n == 1)
            ms = 264 if ws and arm == "plain" else 142
            return dict(seq=n, ok=ok, hy2=not ws, lag_ms=0, ms=ms if ok else 2000)

        snapshots = []
        for j in range(9):
            snapshots.append(dict(
                elapsed=41*i+5*j+1,
                processes={name: dict(cpu=((i % 3 if name == "core" else i)*9+j)/10,
                                      rss_kib=1024, fds=9)
                           for name in ("core", "nginx", "client")},
            ))
        rows.append(dict(
            cycle=i, secondary=arm, replaced=replaced, adaptive=True, frequency=4,
            policy="passive", edge_loss="0%", exit_backlog=128, throttles=0, udp_packets=1,
            samples=[sample(n) for n in range(1, 161)], snapshots=snapshots,
            warm=[sample(n) for n in range(1000, 1024)] if i == 0 else [],
        ))
    return rows


class RecoveryTests(unittest.TestCase):
    def test_matched_full_run(self):
        a, b = (trial(make_trial(k), k) for k in ("plain", "reuse"))
        gate(a, b)
        self.assertEqual(b["fallback_successes"], 1950)
        self.assertEqual(b["cpu_s"], dict(core=39, client=40.4, nginx=40.4))
        self.assertEqual(b["median_mib_per_block"], [3]*15)
        self.assertEqual(b["first_ms"], [392]*15)
        for changes in (dict(missed_returns=1), dict(healthy_errors=1), dict(false_switches=1),
                        dict(first_ms=[1100]*15), dict(fallback_errors=1),
                        dict(fallback_p95_by_fault=[142]*14+[260]), dict(counts=[129]*15)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                gate(a, dict(b, **changes))

    def test_rejects_partial_reset_or_duplicate_evidence(self):
        for corrupt in (
            lambda rows: rows.pop(),
            lambda rows: rows[1].update(cycle=0),
            lambda rows: rows[3].update(warm=rows[0]["warm"]),
            lambda rows: rows[5]["snapshots"].pop(),
            lambda rows: rows[2]["snapshots"][5].update(elapsed=0),
            lambda rows: rows[3]["snapshots"][0]["processes"]["client"].update(cpu=0),
        ):
            rows = make_trial("plain")
            corrupt(rows)
            with self.assertRaises(ValueError):
                trial(rows, "plain")

    def test_mixed_gate_requires_late_reply_continuity_and_resources(self):
        pair = []
        for arm in ("plain", "reuse"):
            rows = make_trial(arm)
            for i, row in enumerate(rows):
                delayed = i % 3 == 1
                row.update(delay="mixed", cooldown_ms=31875, late_window_ms=1000,
                           origin_delay_ms=600 if delayed else 0,
                           sentinel=None if row["replaced"] else True)
                if delayed:
                    row["samples"][0].update(ms=742)
                    row["samples"][1].update(hy2=False)
                    row["samples"][2].update(hy2=False)
            pair.append(trial(rows, arm, mixed=True))
            with self.assertRaises(ValueError):
                trial(rows, arm)
        gate(*pair)
        a, b = pair
        for changes in (dict(lost_streams=1), dict(return_ms=[1250]*15),
                        dict(peak_sampled_mib=4), dict(cpu_s=dict(client=150)),
                        dict(resting_client_fds=[9]*14+[12])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                gate(a, dict(b, **changes))
