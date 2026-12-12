import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "rewrite/client"))
from transport_breaker import TransportBreaker


class BreakerTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.b = TransportBreaker(stall=1, cooldown=10, clock=lambda: self.now)

    def test_no_probe_or_background_work_on_idle(self):
        for t in (0, 30, 300):
            self.now = t
            ticket = self.b.begin()
            self.assertIsNotNone(ticket)
            self.b.finish(ticket, success=True)

    def test_stall_late_completion_and_half_open(self):
        first = self.b.begin()
        self.now = 0.9
        second = self.b.begin()
        self.assertIsNotNone(second)
        self.now = 1
        self.assertIsNone(self.b.begin())
        self.b.finish(first, success=True)
        self.b.finish(second, success=False)
        self.b.finish(None, success=True)
        self.assertIsNone(self.b.begin())
        self.now = 11
        with ThreadPoolExecutor(max_workers=12) as pool:
            attempts = list(pool.map(lambda _: self.b.begin(), range(100)))
        probe, = [ticket for ticket in attempts if ticket is not None]
        self.b.finish(probe, success=True)
        self.assertIsNotNone(self.b.begin())

    def test_failure_during_probe_extends_cooldown(self):
        self.b.finish(self.b.begin(), success=False)
        self.assertIsNone(self.b.begin())
        self.now = 10
        self.b.finish(self.b.begin(), success=False)
        self.now = 19
        self.assertIsNone(self.b.begin())
        self.now = 20
        probe = self.b.begin()
        self.now = 22
        self.assertIsNone(self.b.begin())
        self.b.finish(probe, success=True)
        self.assertIsNone(self.b.begin())
        self.now = 32
        self.assertIsNotNone(self.b.begin())

    def test_slow_outlier_does_not_override_newer_reply(self):
        first = self.b.begin()
        self.now = 0.8
        self.b.finish(self.b.begin(), success=True)
        self.now = 1.1
        self.assertIsNotNone(self.b.begin())
        self.b.finish(first, success=False)
        self.assertIsNotNone(self.b.begin())

    def test_lone_late_reply_requires_success_within_window(self):
        for offset, ok, restored in ((0.3, True, True), (1, True, False), (0.5, False, False)):
            self.now = 0
            b = TransportBreaker(late_window=1, clock=lambda: self.now)
            ticket = b.begin()
            self.now = 0.5
            self.assertIsNone(b.begin())
            self.now += offset
            b.finish(ticket, success=ok)
            b.finish(ticket, success=True)
            self.assertEqual(b.begin() is not None, restored)
        for invalid in (-1, 32, float("nan")):
            with self.assertRaises(ValueError):
                TransportBreaker(late_window=invalid)

    def test_never_reopens_with_ambiguous_or_superseded_feedback(self):
        for event in ("outstanding", "failure", "probe"):
            self.now = 0
            b = TransportBreaker(late_window=1, clock=lambda: self.now)
            ticket = b.begin()
            if event == "outstanding":
                b.begin()
            elif event == "failure":
                b.finish(b.begin(), success=False)
            self.now = 0.5
            self.assertIsNone(b.begin())
            if event == "probe":
                self.now = 33
                self.assertIsNotNone(b.begin())
            b.finish(ticket, success=True)
            self.assertIsNone(b.begin())

    def test_jitter_limit_tracks_sustained_latency_but_bounds_spikes(self):
        with self.assertRaises(ValueError):
            TransportBreaker(limit_jitter=True)
        for limited, slow, divert in ((False, 2, False), (True, 2, True), (True, 3, True), (True, 8, False)):
            policy = TransportBreaker(clock=lambda: self.now, adaptive=True, limit_jitter=limited)
            for n in range(24):
                ticket = policy.begin()
                self.now += 0.19 if n >= 24-slow else 0.14
                policy.finish(ticket, success=True)
            policy.begin()
            self.now += 0.25
            self.assertEqual(policy.begin() is None, divert)

    def test_independent_instances(self):
        self.b.finish(self.b.begin(), success=False)
        self.assertIsNone(self.b.begin())
        self.assertIsNotNone(TransportBreaker().begin())

    def test_invalid_intervals(self):
        for stall, cooldown in ((-1, 10), (0, 1), (1, 1), (2, 1), (1, float("inf"))):
            with self.assertRaises(ValueError):
                TransportBreaker(stall=stall, cooldown=cooldown)

    def test_adaptive_pause_ends_on_late_success(self):
        b = TransportBreaker(adaptive=True, clock=lambda: self.now)
        for _ in range(24):
            token = b.begin()
            self.now += 0.14
            b.finish(token, success=True)
        delayed = b.begin()
        self.now += 0.25
        self.assertIsNone(b.begin())
        b.finish(delayed, success=True)
        self.assertIsNotNone(b.begin())


class EvidenceTests(unittest.TestCase):
    @staticmethod
    def trial(policy):
        return dict(
            policy=policy, replaced=False, udp_packets=160, edge_loss="0%",
            exit_backlog=128, throttles=0,
            samples=[dict(seq=i+1, lag_ms=0, ms=140, hy2=True, ok=True) for i in range(160)],
        )

    def test_gate_distinguishes_switch_from_failure(self):
        from check_breaker import ORDER, pairs, check_gate

        rows = [self.trial(p) for p in ORDER]
        check_gate(pairs(rows), False)
        rows[1]["samples"][5]["hy2"] = False
        with self.assertRaises(ValueError):
            check_gate(pairs(rows), False)
        for row in rows:
            row["replaced"] = True
            for i in range(120):
                if row["policy"] == "control" or i < 2:
                    row["samples"][i].update(ok=False, ms=2000)
                else:
                    row["samples"][i].update(hy2=False, ms=265)
        result = pairs(rows)
        check_gate(result, True)
        self.assertEqual(result[1]["passive"]["first_reply_ms"], 765)
        self.assertEqual(result[1]["control"]["failed"], 120)
        rows[-1]["samples"][-1]["hy2"] = False
        with self.assertRaises(ValueError):
            check_gate(pairs(rows), True)

    def test_refuses_inconsistent_evidence(self):
        from check_breaker import ORDER, pairs

        for change in (
            dict(frequency=10), dict(adaptive=True), dict(udp_packets=0),
            dict(samples=[]), dict(throttles=1), dict(edge_loss="0.25%"),
            dict(policy="control"), dict(replaced=True),
        ):
            rows = [self.trial(p) for p in ORDER]
            rows[-1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                pairs(rows)
        rows = [self.trial(p) for p in ORDER]
        rows[1]["samples"][3]["seq"] = 2
        with self.assertRaises(ValueError):
            pairs(rows)

    def test_secondary_checks_workload_and_order(self):
        from check_breaker import secondary_pairs, check_secondary

        rows = []
        for arm in ("plain", "reuse", "reuse", "plain", "plain", "reuse"):
            row = self.trial("passive")
            row.update(secondary=arm, adaptive=True, frequency=4, replaced=True,
                       warm=[dict(seq=1000+i, hy2=True, ok=True, lag_ms=0, ms=140)
                             for i in range(24)])
            row["samples"][0].update(ok=False)
            for sample in row["samples"][1:130]:
                sample.update(hy2=False, ms=265 if arm == "plain" else 142)
            rows.append(row)
        check_secondary(secondary_pairs(rows))
        rows[-1]["samples"][1]["hy2"] = True
        with self.assertRaises(ValueError):
            check_secondary(secondary_pairs(rows))
        with self.assertRaises(ValueError):
            secondary_pairs(rows[::-1])

    def test_slow_reply_requires_sentinel_and_fast_primary_return(self):
        from check_breaker import delayed_pairs, check_delayed

        rows = []
        for arm in ("strict", "grace", "grace", "strict", "strict", "grace"):
            row = self.trial("passive")
            row.update(delay=arm, secondary="reuse", adaptive=True, frequency=4,
                       sentinel=arm == "grace", origin_delay_ms=600,
                       warm=[dict(seq=1000+i, hy2=True, ok=True, lag_ms=0, ms=140)
                             for i in range(24)])
            row["samples"][0].update(ms=742)
            for sample in row["samples"][1:(131 if arm == "strict" else 3)]:
                sample.update(hy2=False)
            rows.append(row)
        check_delayed(delayed_pairs(rows), False)
        rows[-1]["sentinel"] = False
        with self.assertRaises(ValueError):
            check_delayed(delayed_pairs(rows), False)
        for row in rows:
            row.update(sentinel=None, origin_delay_ms=0, replaced=True)
            row["samples"][0].update(ms=2000, ok=False)
        check_delayed(delayed_pairs(rows), True)
        rows[1]["samples"][1].update(ok=False)
        with self.assertRaises(ValueError):
            check_delayed(delayed_pairs(rows), True)

    def test_backup_compares_matched_recovery_and_cold_reply(self):
        from check_backup import pairs, gate

        rows = []
        for early in (False, True, True, False, False, True):
            row = self.trial("passive")
            row.update(early=early, carriers=[1 if early else 2]*4, cooldown_ms=31875,
                       adaptive=True, secondary="reuse", frequency=4, replaced=True,
                       warm=[dict(seq=1000+i, hy2=True, ok=True, lag_ms=0, ms=140)
                             for i in range(24)])
            row["samples"][0].update(ok=False, ms=2000)
            for sample in row["samples"][1:130]:
                sample.update(hy2=False)
            row["samples"][1].update(ms=225 if early else 265)
            rows.append(row)
        result = pairs(rows)
        self.assertEqual(result[0]["early"]["first_reply_ms"], 475)
        gate(result)
        for change in (dict(carriers=[0]*4), dict(early=False), dict(edge_loss="0.25%")):
            with self.assertRaises(ValueError):
                pairs(rows[:-1] + [dict(rows[-1], **change)])
        rows[-1]["samples"][1].update(ms=260)
        with self.assertRaises(ValueError):
            gate(pairs(rows))
        rows[-1]["samples"][1].update(ok=False)
        with self.assertRaises(ValueError):
            pairs(rows)

    def test_carrier_identity_changes_are_not_latency_thresholds(self):
        from check_backup import rollover

        row = dict(frequency=4, early=True, mux=1, edge_loss="0%", throttles=0,
                   samples=[dict(seq=n, ms=140, lag_ms=0, carriers=[1 if n < 15 else 2])
                            for n in range(1, 391)])
        row["samples"][8]["ms"] = 310
        self.assertEqual([t["seq"] for t in rollover(row)["new_carriers"]], [1, 15])
        row["samples"][3]["carriers"] = []
        with self.assertRaises(ValueError):
            rollover(row)

    def test_controlled_jitter_requires_matched_prewarm_and_healthy_control(self):
        from check_backup import jitter_pairs, jitter_gate

        rows = []
        for limited in (False, True, True, False, False, True):
            row = self.trial("passive")
            row.update(jitter="limited" if limited else "normal", warm_delay_ms=50,
                       early=True, secondary="reuse", cooldown_ms=31875, frequency=4,
                       adaptive=True, sentinel=True, carriers=[0]*4,
                       warm=[dict(seq=1000+i, hy2=True, ok=True, lag_ms=0,
                                  ms=190 if i == 11 else 140) for i in range(24)])
            rows.append(row)
        jitter_gate(jitter_pairs(rows), False)
        rows[1]["sentinel"] = False
        with self.assertRaises(ValueError):
            jitter_pairs(rows)
        for row in rows:
            row.update(sentinel=None, replaced=True, carriers=[1]*4)
            failed = 1 if row["jitter"] == "limited" else 2
            for item in row["samples"][:failed]:
                item.update(ok=False, ms=2000)
            for item in row["samples"][failed:130]:
                item.update(hy2=False)
        jitter_gate(jitter_pairs(rows), True)
        for row in rows:
            row.update(spikes=2, bound_percentile=75 if row["jitter"] == "limited" else 90)
            row["warm"][18].update(ms=190)
        jitter_gate(jitter_pairs(rows), True)
        rows[-1]["bound_percentile"] = 90
        with self.assertRaises(ValueError):
            jitter_pairs(rows)
        rows[-1]["bound_percentile"] = 75
        rows[1]["warm"][18]["ms"] = 140
        with self.assertRaises(ValueError):
            jitter_pairs(rows)
        rows[1]["warm"][18]["ms"] = 190
        rows[1]["warm"][11]["ms"] = 140
        with self.assertRaises(ValueError):
            jitter_pairs(rows)
