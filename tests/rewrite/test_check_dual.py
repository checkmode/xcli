"""Regression coverage for dual-transport evidence and ordering."""
import unittest

from check_dual import ORDER, comparisons, validate, check_recovery


def fixture(name, idle):
    hy = name == "hy2"
    row = dict(dual=name, ws_mux=int(not hy), brutal_mbps=60, exit_edge=True,
               exit_backlog=128, early=False, throttles=0, edge_loss="0%")
    ms = 140 if hy else 260
    pct = dict(p50=ms, p95=ms, p99=ms)
    if idle:
        rounds = []
        for gap in (2, 18, 35):
            rounds.append(dict(
                gap=gap, spike=dict(pct, samples=[ms]*4), resume=dict(pct, samples=[ms]*4),
                idle=[dict(seconds=t) for t in (1, 8, 15, 17, 24, 31, 34) if t < gap],
                udp_spike=8 if hy else 0, udp_resume=8 if hy else 0, udp_idle=0,
            ))
        return dict(row, gate=False, verified=24, width=4, rounds=rounds)
    return dict(
        row, client_ports=2, exit="socks-auth", layer="websocket", client="xray",
        streams=4, mixed_count=96, mixed_samples_ms=[ms]*96, mixed_ms=pct,
        samples=[{}]*13, mbps=dict(d=[80]*12, u=[90]*12), reuse_ms=dict(p50=60),
        cpu_s=dict(core=1, client=1, nginx=1), peak_rss_kib=dict(core=1, client=1, nginx=1),
        udp_packets=100 if hy else 0,
    )


class Dual(unittest.TestCase):
    def test_idle_samples_and_udp(self):
        rows = [fixture(name, True) for name in ORDER]
        pairs = list(comparisons(validate(rows, True), True))
        self.assertEqual([p["resume_max_ms"]["35"] for p in pairs], [[260, 140]]*3)
        for change in (dict(udp_resume=0), dict(gap=34), dict(idle=[])):
            case = [fixture(name, True) for name in ORDER]
            case[-1]["rounds"][-1].update(change)
            with self.assertRaises(ValueError):
                validate(case, True)
        rows[0]["rounds"][0]["resume"]["samples"] = [1]
        with self.assertRaises(ValueError):
            validate(rows, True)

    def test_mixed_requires_evidence_in_both_arms(self):
        rows = [fixture(name, False) for name in ORDER]
        pairs = list(comparisons(validate(rows)))
        self.assertEqual([p["p95_ms"] for p in pairs], [[260, 140]]*3)
        for change in (
            dict(udp_packets=0), dict(ws_mux=1), dict(exit="direct"),
            dict(mixed_samples_ms=[0]*96), dict(brutal_mbps=0), dict(throttles=1),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(rows[:-1] + [dict(rows[-1], **change)])
        with self.assertRaises(ValueError):
            validate(rows[::-1])

    def test_timeout_requires_matched_hy2_pairs(self):
        rows = []
        for arm in ORDER:
            row = fixture("hy2", True)
            row.update(verified=16, quic_idle="default" if arm == "ws" else "both")
            row["rounds"] = row["rounds"][1:]
            for trial, gap in zip(row["rounds"], (35, 50)):
                trial["gap"] = gap
                trial["idle"] = [dict(seconds=t, udp=0)
                                 for t in (1, 8, 15, 17, 24, 31, 34, 44, 47, 49) if t < gap]
                if arm == "ws":
                    trial["resume"] = dict(p50=225, p95=225, p99=225, samples=[225]*4)
            rows.append(row)
        pairs = list(comparisons(validate(rows, timeout=True), idle=True))
        self.assertEqual([p["resume_max_ms"]["35"] for p in pairs], [[225, 140]]*3)
        with self.assertRaises(ValueError):
            validate(rows[:-1] + [dict(rows[-1], quic_idle="client")], timeout=True)
        keep = [dict(row, quic_idle="keepalive") if row["quic_idle"] == "both" else row
                for row in rows]
        validate(keep, keepalive=True)
        bounded = [dict(row, quic_idle="short") if row["quic_idle"] == "both" else row
                   for row in rows]
        validate(bounded, short=True)
        with self.assertRaises(ValueError):
            validate(keep, timeout=True)
        rows[-1]["rounds"][-1]["idle"][1]["udp"] = 50
        with self.assertRaises(ValueError):
            validate(rows, timeout=True)

    def test_fast_open_requires_exact_active_and_passive_totals(self):
        rows = []
        for arm in ORDER:
            enabled = arm == "hy2"
            row = fixture("hy2", True)
            trial = row["rounds"][-1]
            for item in trial["idle"]:
                item["udp"] = 0
            trial["fast_resume"] = dict(
                TCPFastOpenActive=4 if enabled else 0,
                TCPFastOpenPassive=4 if enabled else 0,
                TCPFastOpenActiveFail=0, TCPFastOpenPassiveFail=0,
                TCPFastOpenListenOverflow=0,
            )
            row.update(fast_client=enabled, fast_leg="exit", quic_idle="default",
                       rounds=[trial], verified=8)
            rows.append(row)
        validate(rows, fast=True)
        with self.assertRaises(ValueError):
            validate(rows, timeout=True)
        rows[1]["rounds"][0]["fast_resume"]["TCPFastOpenActive"] = 3
        with self.assertRaises(ValueError):
            validate(rows, fast=True)

    def test_recovery_rejects_stale_connections_and_partial_results(self):
        base = dict(quic_idle="default", failures=0, cold_ms=220,
                    new_ms=[145] * 16, ws_control_ms=265)
        candidate = dict(base, quic_idle="short")
        self.assertEqual(check_recovery([base, candidate]), [145, 145])
        for change in (
            dict(new_ms=[None]*8 + [145]*8, failures=8),
            dict(new_ms=[145]*15), dict(failures=1),
            dict(ws_control_ms=float("inf")), dict(quic_idle="default"),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_recovery([base, dict(candidate, **change)])
