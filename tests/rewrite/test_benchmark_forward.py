"""Exercise the private HTTP exit fixture without requiring Xray or Linux."""
import base64
import socket
import unittest

from benchmark_forward import accept_fixture_connect, receive


class ExitFixture(unittest.TestCase):
    request = b"CONNECT 192.0.2.1:443 HTTP/1.1\r\n"
    field = b"Proxy-Authorization: Basic " + base64.b64encode(b"fixture:local") + b"\r\n"

    def test_preserves_coalesced_bytes(self):
        client, server = socket.socketpair()
        with client, server:
            client.settimeout(1)
            server.settimeout(1)
            client.sendall(self.request + self.field + b"\r\neX")
            accept_fixture_connect(server)
            self.assertEqual(receive(server, 2), b"eX")
            self.assertTrue(client.recv(100).startswith(b"HTTP/1.1 200 "))

    def test_requires_exact_target_and_fixture_user(self):
        for data in (
            self.request,
            self.request + self.field * 2,
            self.request.replace(b":443", b":80") + self.field,
            self.request + self.field.replace(b"Basic", b"Other"),
            b"x" * 8192,
        ):
            client, server = socket.socketpair()
            with client, server:
                client.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 32768)
                client.settimeout(1)
                server.settimeout(1)
                client.sendall(data + b"\r\n")
                with self.assertRaises(ValueError):
                    accept_fixture_connect(server)


class MixedResults(unittest.TestCase):
    def test_rejects_missing_or_incomparable_trials(self):
        from check_mixed import complete, compare

        def trial(limit):
            return dict(
                ws_mux=limit,
                layer="websocket",
                streams=4,
                client="xray",
                exit="socks-auth",
                exit_edge=True,
                exit_backlog=128,
                edge_loss="0%",
                mixed_count=96,
                samples=[{} for _ in range(13)],
                reuse_ms=dict(p50=60),
                mixed_ms=dict(p50=100, p95=140 if limit else 260, p99=310),
                mbps=dict(d=[66] * 12, u=[79] * 12),
                cpu_s=dict(core=1, nginx=1, client=1),
                peak_rss_kib=dict(core=10, nginx=10, client=10),
                throttles=0,
            )

        order = [1, 0]
        rows = [trial(i) for i in order]
        results = complete(rows, order, 12)
        self.assertEqual(next(compare(results))["p95_reduction_pct"], 46.15)
        with self.assertRaises(ValueError):
            complete(rows[:1], order, 12)
        for change in [
            dict(exit_backlog=5),
            dict(exit="http-auth"),
            dict(edge_loss="0.25%"),
            dict(throttles=1),
            dict(mixed_count=95),
            dict(samples=[]),
            dict(reuse_ms=dict(p50=40)),
            dict(mbps=dict(d=[66] * 12, u=[79] * 11)),
            dict(mixed_ms=dict(p50=120, p95=100, p99=200)),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                complete([rows[0], dict(rows[1], **change)], order, 12)

    def test_early_pair_holds_mux_constant_and_requires_off_then_on(self):
        from check_mixed import complete

        trial = dict(
            ws_mux=1, layer="websocket", client="xray", exit="socks-auth",
            streams=4, exit_edge=True, exit_backlog=128, edge_loss="0%",
            throttles=0, mixed_count=2880, samples=[{}] * 361,
            reuse_ms=dict(p50=60), mixed_ms=dict(p50=140, p95=142, p99=146),
            duration_s=1800, heartbeats=361, mbps=dict(d=[66] * 360, u=[79] * 360),
            cpu_s=dict(core=10, nginx=10, client=12),
            peak_rss_kib=dict(core=35000, nginx=14000, client=41000),
        )
        off, on = dict(trial, early=False), dict(trial, early=True)
        self.assertEqual(
            complete([off, on], [1, 1], 360, early_pair=True), [off, on]
        )
        for pair in (
            [on, off], [off, off], [on, on], [off, dict(on, ws_mux=0)],
            [off, dict(on, heartbeats=360)], [off, dict(on, duration_s=1799)],
        ):
            with self.assertRaises(ValueError):
                complete(pair, [1, 1], 360, early_pair=True)
        with self.assertRaises(ValueError):
            complete([dict(off, ws_mux=0), on], [0, 1], 360)

    def test_fast_open_requires_complete_kernel_counts(self):
        from check_mixed import check_fast_open

        def counters(n):
            return dict(
                TCPFastOpenActive=n,
                TCPFastOpenPassive=n,
                TCPFastOpenActiveFail=0,
                TCPFastOpenPassiveFail=0,
                TCPFastOpenListenOverflow=0,
            )

        off = dict(
            fast_leg="exit", fast_client=False, exit="socks-auth", early=False,
            edge_loss="0%", fast_counts=counters(0), fast_total=counters(0),
        )
        on = dict(off, fast_client=True, fast_counts=counters(100), fast_total=counters(5862))
        check_fast_open([off, on])
        for change in (
            dict(fast_leg="access"), dict(early=True), dict(fast_client=False),
            dict(fast_counts=counters(0)), dict(fast_total=counters(5861)),
            dict(fast_total=dict(counters(5862), TCPFastOpenActiveFail=1)),
        ):
            with self.assertRaises(ValueError):
                check_fast_open([off, dict(on, **change)])

    def test_matched_transports_and_kernel_accounting(self):
        from check_mixed import complete, compare

        order = [0, 1, 1, 0, 0, 1]

        def counters(n):
            return dict(
                TCPFastOpenActive=n, TCPFastOpenPassive=n, TCPFastOpenActiveFail=0,
                TCPFastOpenPassiveFail=0, TCPFastOpenListenOverflow=0,
            )

        def trial(i, h2):
            ms = 120 if i else 240
            row = dict(
                layer="websocket", client="xray", exit="socks-auth", ws_mux=0,
                client_ports=1, exit_edge=True, exit_backlog=128, early=False,
                edge_loss="0%", streams=4, mixed_count=96, samples=[{}] * 13,
                mixed_samples_ms=[ms] * 96, reuse_ms=dict(p50=60),
                mixed_ms=dict(p50=ms, p95=ms, p99=ms), throttles=0,
                mbps=dict(d=[70] * 12, u=[80] * 12),
                cpu_s=dict(core=1, nginx=1, client=1),
                peak_rss_kib=dict(core=10, nginx=10, client=10),
            )
            if h2:
                return dict(row, layer="h2", preread_kib=256) if i else row
            return dict(
                row, ws_mux=i, client_ports=1+i, fast_client=bool(i), fast_leg="exit",
                fast_counts=counters(i * 100), fast_total=counters(i * 293),
            )

        for h2, changes in (
            (True, [dict(preread_kib=64), dict(h2_single=True), dict(ws_mux=1)]),
            (False, [dict(fast_total=counters(292)), dict(fast_client=False)]),
        ):
            rows = [trial(i, h2) for i in order]
            flags = dict(h2_pair=h2, combined=not h2)
            pairs = compare(complete(rows, order, 12, **flags))
            self.assertEqual([p["p95_reduction_pct"] for p in pairs], [50] * 3)
            for change in changes + [dict(client_ports=3), dict(mixed_samples_ms=[])]:
                with self.subTest(change=change, h2=h2), self.assertRaises(ValueError):
                    complete(rows[:-1] + [dict(rows[-1], **change)], order, 12, **flags)


    def test_h2_soaks_require_both_streams_and_ordered_profiles(self):
        from check_mixed import complete, compare

        def trial(ms, bound):
            pct = dict(p50=ms, p95=ms, p99=ms)
            sample = {k: dict(fds=8, rss_kib=100) for k in ("client", "core", "nginx")}
            return dict(
                layer="h2", h2_split=True, h2_single=not bound, h2_bound=bound,
                preread_kib=256, ws_mux=0, client_ports=2, client="xray",
                exit="socks-auth", exit_edge=True, exit_backlog=128, edge_loss="0%",
                streams=4, mixed_count=2880, mixed_samples_ms=[ms] * 2880,
                samples=[sample] * 361, reuse_ms=dict(p50=60), mixed_ms=pct,
                heartbeat_ms=pct, heartbeat_samples_ms=[ms] * 361,
                bulk_heartbeat_ms=pct, bulk_heartbeat_samples_ms=[ms] * 361,
                heartbeats=361, duration_s=1800, throttles=0,
                mbps=dict(d=[70] * 360, u=[80] * 360),
                cpu_s=dict(core=1, nginx=1, client=1),
                peak_rss_kib=dict(core=100, nginx=100, client=100),
            )

        a, b = trial(150, 0), trial(120, 4)
        ws = dict(a, layer="websocket", h2_single=False, h2_split=False, client_ports=1)
        hybrid = dict(b, h2_bound=0, hybrid=True)
        complete([ws, hybrid], [0, 1], 360, hybrid=True)
        order = [0, 1, 1, 0, 0, 1]
        big = []
        for arm in order:
            row = hybrid if arm else ws
            big.append(dict(
                row, bulk_streams=1, bulk_bytes=32 * 1024**2, samples=[{}] * 5,
                mixed_count=32, mixed_samples_ms=row["mixed_samples_ms"][:32],
                mbps=dict(d=[130] * 4, u=[100] * 4),
            ))
        complete(big, order, 4, hybrid=True)
        wide = [dict(row, preread_kib=4096) if arm else row
                for row, arm in zip(big, order)]
        complete(wide, order, 4, hybrid=True)
        with self.assertRaises(ValueError):
            complete(wide[:-1] + [big[-1]], order, 4, hybrid=True)
        window = [dict(big[1], preread_kib=2048 if i else 256,
                       mbps=dict(d=[130]*4, u=[150 if i else 50]*4)) for i in order]
        pairs = compare(complete(window, order, 4, window=True))
        self.assertEqual([p["bulk_ratio"]["u"] for p in pairs], [3] * 3)
        with self.assertRaises(ValueError):
            complete([dict(window[0], preread_kib=64)] + window[1:], order, 4, window=True)
        for change in (dict(bulk_bytes=0), dict(bulk_streams=4), dict(edge_loss="0.25%")):
            with self.assertRaises(ValueError):
                complete(big[:-1] + [dict(big[-1], **change)], order, 4, hybrid=True)
        for bad in (a, b, dict(hybrid, h2_single=True), dict(hybrid, client_ports=1)):
            with self.assertRaises(ValueError):
                complete([ws, bad], [0, 1], 360, hybrid=True)
        with self.assertRaises(ValueError):
            complete([ws, hybrid], [0, 1], 360, h2_pair=True)
        del a["h2_bound"]
        rows = complete([a, b], [0, 1], 360, bounded=True)
        self.assertEqual(next(compare(rows))["p95_reduction_pct"], 20)
        for change in (
            dict(h2_single=True), dict(h2_bound=3), dict(heartbeat_samples_ms=[]),
            dict(bulk_heartbeat_samples_ms=[120] * 360), dict(mixed_samples_ms=[]),
            dict(bulk_heartbeat_ms=dict(p50=120, p95=121, p99=121)),
            dict(duration_s=1799), dict(h2_split=False), dict(client_ports=1),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                complete([a, dict(b, **change)], [0, 1], 360, bounded=True)
        with self.assertRaises(ValueError):
            complete([b, a], [0, 1], 360, bounded=True)


class EdgeModes(unittest.TestCase):
    def test_shell_dispatches_isolated_pairs(self):
        import os
        from pathlib import Path
        import subprocess
        import tempfile

        script = Path(__file__).resolve().with_name("benchmark_edge.sh")
        with tempfile.TemporaryDirectory() as directory:
            stub = Path(directory) / "systemd-run"
            stub.write_text(
                '#!/bin/sh\nfor item do\ncase "$item" in\n'
                '  --setenv=BENCH_*) printf "%s " "${item#--setenv=BENCH_}" ;;\n'
                '  PrivateNetwork=yes) printf "PRIVATE=yes " ;;\n'
                'esac\ndone\necho\n'
            )
            stub.chmod(0o700)
            env = dict(os.environ, PATH=directory + os.pathsep + os.environ["PATH"])
            for mode in (
                "combined", "combined-wide", "combined-weak", "h2-mixed",
                "h2-weak", "h2-single", "h2-single-weak", "h2-window", "h2-fault",
                "h2-split", "h2-split-weak", "h2-split-fault",
                "h2-base", "h2-split-soak", "h2-bound-soak", "h2-bound-fault",
                "h2-bound", "h2-bound-weak",
                "hybrid", "hybrid-weak", "hybrid-soak", "hybrid-fault",
                "dual-fast", "dual-fast-recover",
                "native-aged", "native-pairs", "native-mixed", "native-weak", "native-cut",
                "native-soak-128", "native-soak-1024",
                "double-loss", "double-healthy", "double-weak", "double-backup",
                "jitter-loss", "jitter-healthy", "jitter-weak", "jitter-backup",
                "dial-hy2-joint-long-adaptive", "dial-hy2-joint-long-observed",
                "dial-hy2-joint-rhythm", "dial-hy2-joint-silent", "dial-hy2-joint-broken",
                "dial-hy2-joint-join-spacing", "dial-hy2-joint-join-peer",
                "dial-hy2-joint-repair", "dial-hy2-joint-spacing", "dial-hy2-joint-peer",
                "dial-hy2-joint-cut", "dial-hy2-joint-pairs", "dial-hy2-joint-quads",
                "dial-hy2-joint-boundary", "dial-hy2-joint-feedback",
                "dial-hy2-fixed", "dial-hy2-fixed-weak",
                *(f"dial-hy2-arrival-{case}" for case in ("20-30000", "20-62500", "40-30000", "40-62500", "40-95000")),
                *(f"dial-hy2-join-{rtt}" for rtt in (20, 40, 60)),
                *(f"dial-hy2-probes-{case}" for case in ("step", "weak", "steady")),
                *(f"dial-hy2-upload-{case}" for case in ("step", "weak", "steady")),
                *(f"dial-hy2-paired-{case}" for case in ("step", "weak", "steady")),
                *(f"dial-hy2-bounded-{case}" for case in ("step", "weak", "narrow", "steady", "rtt20", "rtt60")),
                *(f"dial-hy2-ledger-{case}" for case in ("step", "steady", "weak", "fixed", "narrow")),
                *(f"dial-hy2-sustain-{arm}" for arm in ("stock", "rapid", "ledger", "bounded", "join", "cadence")),
                "dial-hy2-rebound",
                "dial-hy2-factor-soak-stock", "dial-hy2-factor-soak-rapid", "dial-hy2-factor-soak-both",
                *(f"dial-hy2-factor-{case}-{i}" for case in ("weak", "steady", "step", "fixed") for i in range(1, 4)),
                "dial-hy2-duet", "dial-hy2-duet-step",
                "dial-hy2-wave-pulse", "dial-hy2-wave-pulse-narrow", "dial-hy2-wave-pulse-weak",
                "dial-hy2-wave-pulse-steady",
                "dial-hy2-catchup", "dial-hy2-catchup-step", "dial-hy2-catchup-weak", "dial-hy2-catchup-late",
                "dial-hy2-balance", "dial-hy2-balance-step", "dial-hy2-balance-weak",
                "dial-hy2-balance-fixed", "dial-hy2-balance-late",
                "dial-hy2-rx-restore-clean", "dial-hy2-rx-restore-weak",
                "dial-hy2-rx-glide-clean", "dial-hy2-rx-glide-weak",
                "dial-hy2-rx-early-clean", "dial-hy2-rx-early-weak",
                "dial-hy2-rx-verify-clean", "dial-hy2-rx-verify-weak",
                "dial-hy2-rx-clean", "dial-hy2-rx-weak",
                "dial-hy2-creditwide-clean", "dial-hy2-creditwide-weak",
                "dial-hy2-creditpair-clean", "dial-hy2-creditpair-weak",
                "dial-hy2-stage-clean", "dial-hy2-stage-weak",
                "dial-hy2-center-clean", "dial-hy2-center-weak",
                "dial-hy2-forecast-clean", "dial-hy2-forecast-weak",
                "dial-hy2-follow-clean", "dial-hy2-follow-weak",
                "dial-hy2-recur-clean", "dial-hy2-recur-weak",
                "dial-hy2-idle-weak-center",
                *(f"dial-hy2-idle-{profile}-{arm}" for profile in ("clean", "weak") for arm in ("cadence", "forecast")),
                *(f"dial-hy2-endure-{profile}-{arm}" for profile in ("clean", "weak") for arm in ("base", "glide")),
                *(f"dial-hy2-dualrun-{suffix}" for suffix in ("base", "elastic", "lease", "join", "cadence")),
                *(f"dial-hy2-cross-{suffix}" for suffix in ("step", "trace", "far", "weak")),
                *(f"dial-hy2-lease-{suffix}" for suffix in ("steady", "step", "trace", "far", "weak")),
                *(f"dial-hy2-margin-{suffix}" for suffix in ("steady", "step", "trace", "far", "weak")),
                *(f"dial-hy2-timing-{suffix}" for suffix in ("shift", "phase", "sham")),
                *(f"dial-hy2-guard-{suffix}" for suffix in ("clean", "down", "cut")),
                *(f"dial-hy2-split-{suffix}" for suffix in ("steady", "step", "weak", "cut", "bulk")),
                *(f"dial-hy2-{kind}{suffix}" for kind in ("slope", "light") for suffix in ("", "-weak", "-step")),
                "dial-hy2-share", "dial-hy2-share-step", "dial-hy2-share-weak", "dial-hy2-share-fixed",
                *(f"dial-hy2-retransmit-{kind}" for kind in ("step","early-weak","late-weak")),
                *(f"dial-hy2-timeline-{kind}" for kind in ("step","early-weak","late-weak")),
                *(f"dial-hy2-threshold-{kind}" for kind in ("step","early","late","early-weak","late-weak")),
                *(f"dial-hy2-rttprobe-{kind}" for kind in ("step", "weak", "steady")),
                *(f"dial-hy2-feedback-{kind}" for kind in ("step", "weak", "steady")),
                *(f"dial-hy2-grid-{kind}" for kind in ("step", "weak", "steady")),
                *(f"dial-hy2-ceiling-{kind}" for kind in ("step", "weak", "steady")),
                *(f"dial-hy2-core-{kind}" for kind in ("stock", "bounded", "step", "steady", "weak")),
                "dial-hy2-wave-soak-rapid", "dial-hy2-wave-soak-stock",
                "dial-hy2-wave-carry", "dial-hy2-wave-carry-pair", "dial-hy2-wave-carry-direct",
                "dial-hy2-wave-carry-weak", "dial-hy2-wave-carry-narrow",
                "dial-hy2-wave-credit-pair", "dial-hy2-wave-credit-narrow", "dial-hy2-wave-credit", "dial-hy2-wave-credit-weak", "dial-hy2-wave-credit-steady", "dial-hy2-wave-credit-fixed",
                "dial-hy2-wave-adaptive", "dial-hy2-wave-flight", "dial-hy2-wave-rapid",
                "dial-hy2-wave-rapid-weak", "dial-hy2-wave-rapid-steady", "dial-hy2-wave-rapid-fixed",
                "dial-hy2-step", "dial-hy2-step-weak", "dial-hy2-steady",
                "hy2-flow-paced", "hy2-flow-paced-weak",
                "hy2-flow-cap", "hy2-flow-cap-weak",
                "hy2-flow-long", "hy2-flow-long-weak", "hy2-flow-cc", "hy2-flow-cc-weak",
                "hy2-flow", "hy2-flow-weak", "hy2-flow-short", "dial-hy2-flow-chain", "dial-hy2-flow-loss",
                "hy2-lead-fault", "hy2-lead-http", "hy2-lead-socks",
                "hy2-first-both", "hy2-first-wave", "hy2-first-access", "hy2-first-exit",
                "dial-hy2-group", "dial-hy2-group-single-soak", "dial-hy2-group-cut", "dial-hy2-group-pairs", "dial-hy2-group-soak", "dial-hy2-group-weak",
                "dial-hy2-overlap", "dial-hy2-predict", "dial-hy2-demand", "dial-hy2-meter", "dial-hy2-soak-stock", "dial-hy2-soak-append", "dial-hy2-soak-mapped",
                "dial-weak", "dial-cut", "dial-paths", "dial-combined-paths", "dial-ledger-paths", "dial-bounded-paths", "dial-bounded-http", "dial-pairs", "dial-burst", "dial-soak-stock", "dial-soak-warm",
                "reserve-clean", "reserve-cut", "reserve-long",
                "rollover-3", "rollover-4", "rto-up", "rto-down", "rto-mixed", "rto-paired",
                "backup-cold", "backup-busy", "backup-weak",
                "delayed-origin", "delayed-fault", "mixed-recovery-plain", "mixed-recovery-reuse",
                "secondary-reuse", "secondary-busy", "recovery-plain", "recovery-reuse",
                "breaker-loss", "breaker-clean", "breaker-weak", "adaptive-loss",
                "adaptive-clean", "adaptive-weak", "adaptive-busy",
                "dual-recover", "dual-keepalive-check", "dual-short", "dual-short-recover",
                "dual-idle", "dual-mixed", "dual-weak", "dual-timeout", "dual-client-only", "dual-keepalive",
                "hybrid-4m", "hybrid-4m-four",
                "hybrid-large", "hybrid-large-four", "hybrid-window", "hybrid-window-four",
            ):
                with self.subTest(mode=mode):
                    run_env = dict(env, BENCH_NATIVE_CLIENT="/tmp/test") if mode.startswith("native-") else env
                    if mode.startswith("dial-"):
                        run_env = dict(env, BENCH_TRIAL_SERVER="/tmp/test-core")
                    output = subprocess.check_output(["sh", script, mode], env=run_env, text=True)
                    rows = [dict(item.split("=", 1) for item in line.split())
                            for line in output.splitlines()]
                    self.assertTrue(all(row["PRIVATE"] == "yes" for row in rows))
                    if mode.startswith(("dial-hy2-join-", "dial-hy2-arrival-")):
                        self.assertEqual([r["GROUP"] for r in rows], "recovery join join recovery recovery join".split())
                        for r in rows:
                            self.assertEqual((r["CONTROL"], r["FACTOR"], r["RESERVE"]), ("bounded", "6", "warm"))
                            if "arrival" in mode:
                                exit_ms, offset = mode.split("-")[-2:]
                                self.assertEqual((r["PROBE_US"], r["ACCESS_DELAY"]), (offset, "20"))
                                self.assertEqual(int(r["EXIT_DELAY"])*2, int(exit_ms))
                            else:
                                self.assertEqual(int(r["ACCESS_DELAY"])*2, int(mode.split("-")[-1]))
                        continue
                    if mode.startswith(("dial-hy2-upload-", "dial-hy2-probes-")):
                        self.assertTrue(all(r["PROBE_EVENTS"] == str(int("probes" in mode)) for r in rows))
                        self.assertEqual([r["UPLOAD_MIB"] for r in rows], "8 2 2 8 8 2".split())
                        for r in rows:
                            self.assertEqual((r["CONTROL"], r["FACTOR"], r["GROUP"]), ("bounded", "6", "recovery"))
                            self.assertEqual(r["STEP"], "0" if mode.endswith("steady") else "1")
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                        continue
                    self.assertTrue(all(r["UPLOAD_MIB"] == "0" for r in rows))
                    if mode.startswith(("dial-hy2-ledger-", "dial-hy2-bounded-", "dial-hy2-paired-")):
                        from check_ledger import ORDERS, rotations
                        orders = rotations(("rapid", "ledger", "bounded")) if "bounded" in mode else ORDERS
                        if "paired" in mode:
                            orders = (("stock", "bounded"), ("bounded", "stock"), ("stock", "bounded"))
                        self.assertEqual([r["CONTROL"] for r in rows], [a for order in orders for a in order])
                        for r in rows:
                            delay = {"rtt20": "10", "rtt60": "30"}.get(mode.split("-")[-1], "20")
                            self.assertEqual(r["ACCESS_DELAY"], delay)
                            self.assertEqual((r["FACTOR"], r["RESERVE"], r["GROUP"]), ("6", "warm", "recovery"))
                            self.assertEqual(r["STEP"], "0" if mode.endswith("steady") else "1")
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                            self.assertEqual(r["RESTORE"], "65" if mode.endswith("narrow") else "100")
                            self.assertEqual(r["COMPENSATION"], "0" if mode.endswith("fixed") else "1")
                        continue
                    if mode.startswith("dial-hy2-sustain-"):
                        r, = rows
                        self.assertEqual((r["FACTOR"], r["WINDOWS"], r["COMPENSATION"]), ("7", "45", "1"))
                        arm = mode.split("-")[-1]
                        pending = arm in ("join", "cadence")
                        self.assertEqual(r["GROUP"], arm if pending else "recovery")
                        self.assertEqual((r["CONTROL"], r["RESERVE"]), ("bounded" if pending else arm, "warm"))
                        continue
                    if mode == "dial-hy2-rebound":
                        from check_factor import BURST_ORDER
                        self.assertEqual(tuple(r["GROUP"] for r in rows), BURST_ORDER)
                        for r in rows:
                            self.assertEqual((r["FACTOR"], r["WINDOWS"], r["COMPENSATION"]), ("5", "3", "0"))
                            self.assertEqual((r["CONTROL"], r["RESERVE"]), ("rapid", "warm"))
                        continue
                    if mode.startswith("dial-hy2-factor-soak-"):
                        r, = rows
                        self.assertEqual((r["FACTOR"], r["WINDOWS"], r["COMPENSATION"]), ("4", "45", "0"))
                        self.assertEqual(r["CONTROL"], "stock" if mode.endswith("stock") else "rapid")
                        self.assertEqual(r["RESERVE"], "warm" if mode.endswith("both") else "stock")
                        continue
                    if mode.startswith("dial-hy2-factor-"):
                        from check_factor import ARMS, ORDERS
                        block = int(mode[-1])
                        self.assertEqual([r["CONTROL"]+"-"+r["RESERVE"] for r in rows],
                                         [ARMS[i] for i in ORDERS[block-1]])
                        for r in rows:
                            self.assertEqual(r["FACTOR"], str(block))
                            self.assertEqual(r["COMPENSATION"], "0" if "fixed" in mode else "1")
                            self.assertEqual((r["FLOW"], r["WAVE"], r["PLAIN_PATH"]), ("3", "1", "1"))
                            self.assertEqual(r["STEP"], "0" if "steady" in mode else "1")
                            self.assertEqual(r["LOSS"], "0.25%" if "weak" in mode else "0%")
                            self.assertEqual((r["GROUP"], r["METER"]),
                                             ("recovery", "mapped") if r["RESERVE"] == "warm" else ("off", "stock"))
                        continue
                    self.assertTrue(all(r["FACTOR"] == "0" for r in rows))
                    if mode.startswith("dial-hy2-idle-"):
                        r, = rows
                        self.assertEqual((r["GROUP"], r["WINDOWS"], r["PROBE_US"]), (mode.split("-")[-1], "45", "30000"))
                        self.assertEqual((r["TRACE_OPEN"], r["RX_MODE"], r["STREAM_KIB"]), ("1", "off", "0"))
                        self.assertEqual((r["FLIGHT_LIMIT"], r["LIGHT_PEER"], r["SPLIT_EXIT"]), ("lease", "1", "1"))
                        self.assertEqual(r["LOSS"], "0.25%" if "weak" in mode else "0%")
                        continue
                    if mode.startswith("dial-hy2-endure-"):
                        r, = rows
                        self.assertEqual((r["RX_MODE"], r["RX_DETAIL"], r["STREAM_KIB"]), (mode.split("-")[-1], "1", "8192"))
                        self.assertEqual((r["GROUP"], r["WINDOWS"], r["PROBE_US"]), ("cadence", "45", "30000"))
                        self.assertEqual((r["FLIGHT_LIMIT"], r["LIGHT_PEER"], r["SPLIT_EXIT"]), ("lease", "1", "1"))
                        self.assertEqual(r["LOSS"], "0.25%" if "weak" in mode else "0%")
                        continue
                    if mode.startswith("dial-hy2-stage-"):
                        order = "base glide step glide step base step base glide".split()
                        self.assertEqual([r["RX_MODE"] for r in rows], order)
                        for i, r in enumerate(rows):
                            self.assertEqual((r["TRACE_OPEN"], r["IDLE_SHIFT"], r["GROUP"]), ("1", str(1+i//3), "center"))
                            self.assertEqual((r["RX_DETAIL"], r["STREAM_KIB"], r["WINDOWS"]), ("1", "8192", "4"))
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                        continue
                    if mode.startswith("dial-hy2-rx-"):
                        order = "base fixed adaptive fixed adaptive base adaptive base fixed".split()
                        if "early" in mode:
                            order = "base adaptive early adaptive early base early base adaptive".split()
                        if "glide" in mode:
                            order = "base adaptive glide adaptive glide base glide base adaptive".split()
                        if "restore" in mode:
                            order = "base glide restore glide restore base restore base glide".split()
                        self.assertTrue(all(r["RX_DETAIL"] == ("1" if "early" in mode or "glide" in mode or "restore" in mode else "0") for r in rows))
                        self.assertEqual([r["RX_MODE"] for r in rows], order[:3] if "verify" in mode else order)
                        for r in rows:
                            self.assertEqual((r["GROUP"], r["WINDOWS"], r["PROBE_US"]), ("cadence", "4", "30000"))
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                            self.assertEqual(r["STREAM_KIB"], "8192" if r["RX_MODE"] in ("base", "glide", "restore") else "704")
                        continue
                    self.assertTrue(all(r["RX_MODE"] == "off" for r in rows))
                    if mode.startswith(("dial-hy2-creditpair-", "dial-hy2-creditwide-")):
                        n = "1152" if "wide" in mode else "704"
                        self.assertEqual([r["STREAM_KIB"] for r in rows], ["8192", n, n, "8192", "8192", n])
                        for r in rows:
                            self.assertEqual((r["GROUP"], r["WINDOWS"], r["PROBE_US"]), ("cadence", "4", "30000"))
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                        continue
                    self.assertTrue(all(r["STREAM_KIB"] == "0" for r in rows))
                    if mode.startswith("dial-hy2-center-"):
                        self.assertEqual([r["GROUP"] for r in rows], "forecast center center forecast forecast center".split())
                        self.assertEqual([r["IDLE_SHIFT"] for r in rows], "1 1 2 2 3 3".split())
                        for r in rows:
                            self.assertEqual((r["WINDOWS"], r["PROBE_US"], r["TRACE_OPEN"]), ("4", "30000", "1"))
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                        continue
                    self.assertTrue(all(r["IDLE_SHIFT"] == "0" for r in rows))
                    if mode.startswith("dial-hy2-forecast-"):
                        self.assertEqual([r["GROUP"] for r in rows], "cadence forecast forecast cadence cadence forecast".split())
                        for r in rows:
                            self.assertEqual((r["WINDOWS"], r["PROBE_US"], r["TRACE_OPEN"]), ("4", "30000", "1"))
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                        continue
                    self.assertTrue(all(r["TRACE_OPEN"] == "0" for r in rows))
                    if mode.startswith("dial-hy2-follow-"):
                        self.assertEqual([r["GROUP"] for r in rows], "cadence follow follow cadence cadence follow".split())
                        for r in rows:
                            self.assertEqual((r["WINDOWS"], r["PROBE_US"], r["FLIGHT_LIMIT"]), ("4", "30000", "lease"))
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                        continue
                    if mode.startswith("dial-hy2-recur-"):
                        self.assertEqual([r["GROUP"] for r in rows], "join cadence cadence join join cadence".split())
                        self.assertEqual([r["PROBE_US"] for r in rows], "30000 30000 62500 62500 95000 95000".split())
                        for r in rows:
                            self.assertEqual((r["WINDOWS"], r["LEASE"], r["FLIGHT_LIMIT"]), ("4", "2", "lease"))
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                        continue
                    if mode.startswith("dial-hy2-dualrun-"):
                        self.assertEqual(len(rows), 1)
                        r = rows[0]
                        arm = mode.split("-")[-1]
                        history = arm in ("join", "cadence")
                        self.assertEqual(r["FLIGHT_LIMIT"], "lease" if history else arm)
                        self.assertEqual((r["WINDOWS"], r["STEP"], r["LEASE"]), ("45", "1", "2"))
                        self.assertEqual((r["DROP_TEST"], r["FLIGHT_TRACE"]), ("normal", "0"))
                        self.assertEqual((r["GROUP"], r["RESERVE"], r["CONTROL"]), (arm if history else "recovery", "warm", "bounded"))
                        self.assertEqual((r["LIGHT_PEER"], r["SPLIT_EXIT"], r["LOSS"]), ("1", "1", "0%"))
                        continue
                    if mode.startswith(("dial-hy2-margin-", "dial-hy2-lease-", "dial-hy2-cross-")):
                        lease = mode.startswith("dial-hy2-lease-")
                        cross = mode.startswith("dial-hy2-cross-")
                        self.assertTrue(all(r["LEASE"] == ("2" if cross else str(int(lease))) for r in rows))
                        b = "lease" if lease else "trim"
                        order = ("base elastic lease revoke revoke lease elastic base elastic base revoke lease".split()
                                 if cross else ["base", b, b, "base", "base", b])
                        self.assertEqual([r["FLIGHT_LIMIT"] for r in rows], order)
                        for r in rows:
                            self.assertEqual(r["FLIGHT_TRACE"], str(int(mode.endswith("trace"))))
                            self.assertEqual(r["DROP_TEST"], "off" if mode.endswith("steady") else
                                             "far" if mode.endswith("far") else "normal")
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                            self.assertEqual((r["GROUP"], r["RESERVE"], r["CONTROL"]), ("recovery", "warm", "bounded"))
                            self.assertEqual((r["LIGHT_PEER"], r["SPLIT_EXIT"]), ("1", "1"))
                        continue
                    self.assertTrue(all(r["FLIGHT_LIMIT"] == "off" and r["FLIGHT_TRACE"] == "0" for r in rows))
                    if mode.startswith("dial-hy2-timing-"):
                        a, b = {"shift": ("early", "late"), "phase": ("near", "far"),
                                "sham": ("normal", "sham")}[mode.split("-")[-1]]
                        self.assertEqual([r["DROP_TEST"] for r in rows], [a, b, b, a, a, b])
                        for r in rows:
                            self.assertEqual((r["GROUP"], r["RESERVE"], r["CONTROL"]), ("recovery", "warm", "bounded"))
                            self.assertEqual((r["STEP"], r["LIGHT_PEER"], r["SPLIT_EXIT"]), ("1", "1", "1"))
                        continue
                    self.assertTrue(all(r["DROP_TEST"] == "off" for r in rows))
                    if mode.startswith("dial-hy2-guard-"):
                        self.assertEqual([r["GROUP"] for r in rows], "recovery guard guard recovery recovery guard".split())
                        for r in rows:
                            self.assertEqual(r["ALL_CUT"], str(int(mode.endswith("-down"))))
                            self.assertEqual(r["RESERVE"], "warm" if mode.endswith("-clean") else "cut")
                            self.assertEqual((r["SPLIT_EXIT"], r["SHARE"], r["CONTROL"]), ("1", "1", "bounded"))
                            self.assertEqual((r["STEP"], r["LIGHT_PEER"], r["METER"]), ("1", "1", "mapped"))
                        continue
                    if mode.startswith("dial-hy2-split-"):
                        a, b = ("warm", "cut") if mode.endswith("-cut") else ("stock", "warm")
                        self.assertEqual([r["RESERVE"] for r in rows], [a, b, b, a, a, b])
                        for r in rows:
                            self.assertEqual((r["SPLIT_EXIT"], r["SHARE"], r["CONTROL"]), ("1", "1", "bounded"))
                            self.assertEqual(r["LIGHT_PEER"], "0" if mode.endswith("bulk") else "1")
                            self.assertEqual(r["STEP"], "0" if mode.endswith("steady") else "1")
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                            self.assertEqual((r["GROUP"], r["METER"]), ("off", "stock") if r["RESERVE"] == "stock"
                                             else ("recovery", "mapped"))
                        continue
                    self.assertTrue(all(r["SPLIT_EXIT"] == "0" for r in rows))
                    if mode.startswith(("dial-hy2-share", "dial-hy2-balance", "dial-hy2-catchup", "dial-hy2-duet", "dial-hy2-slope", "dial-hy2-light")):
                        a, b = ("rapid", "balance") if "balance" in mode else ("stock", "rapid")
                        if "slope" in mode or "light" in mode:
                            a, b = "bounded", "slope"
                        self.assertTrue(all(r["LIGHT_PEER"] == str(int("light" in mode)) for r in rows))
                        if "duet" in mode:
                            a, b = "rapid", "pulse"
                        if "catchup" in mode:
                            a, b = "balance", "catchup"
                        self.assertEqual([r["CONTROL"] for r in rows], [a, b, b, a, a, b])
                        for r in rows:
                            self.assertEqual(r["STAGGER"], "2" if mode.endswith("late") else "0")
                            self.assertEqual((r["SHARE"], r["WAVE"], r["FLOW"], r["WINDOWS"]), ("1", "1", "3", "1"))
                            self.assertEqual(r["STEP"], "1" if mode.endswith("step") else "0")
                            self.assertEqual(r["COMPENSATION"], "0" if mode.endswith("fixed") else "1")
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                        continue
                    self.assertTrue(all(r["SHARE"] == "0" for r in rows))
                    if mode.startswith(("dial-hy2-core-", "dial-hy2-ceiling-", "dial-hy2-grid-", "dial-hy2-feedback-", "dial-hy2-rttprobe-", "dial-hy2-threshold-", "dial-hy2-timeline-", "dial-hy2-retransmit-")):
                        from check_threshold import ORDER as threshold_order
                        from check_rttprobe import ORDER as pulse_order
                        from check_feedback import ORDER as feedback_order
                        from check_grid import ORDER as grid_order
                        kind = mode.split("-")[-1]
                        soak = kind in ("stock", "bounded")
                        self.assertEqual([r["CONTROL"] for r in rows],
                                         list(threshold_order) if any(m in mode for m in ("threshold","timeline","retransmit")) else
                                         list(pulse_order) if "rttprobe" in mode else
                                         list(feedback_order) if "feedback" in mode else
                                         list(grid_order) if "grid" in mode else
                                         "bounded ceiling ceiling bounded bounded ceiling".split()
                                         if "ceiling" in mode else
                                         [kind] if soak else "stock bounded bounded stock stock bounded".split())
                        for r in rows:
                            self.assertEqual(r["TIMELINE"], "1" if "timeline" in mode or "retransmit" in mode else "0")
                            self.assertEqual(r["RETRY_TRACE"], "1" if "retransmit" in mode else "0")
                            self.assertEqual(r["RESTORE_MS"], "-250" if "-early" in mode else
                                             "250" if "-late" in mode else "0")
                            self.assertEqual((r["CORE_BUILD"], r["COMPENSATION"], r["RESERVE"]), ("1", "1", "off"))
                            self.assertEqual(r["WINDOWS"], "45" if soak else "1")
                            self.assertEqual(r["STEP"], "0" if kind == "steady" else "1")
                            self.assertEqual(r["LOSS"], "0.25%" if kind == "weak" else "0%")
                        continue
                    self.assertTrue(all(r["CORE_BUILD"] == "0" for r in rows))
                    if mode.startswith("dial-hy2-wave-soak-"):
                        r, = rows
                        self.assertEqual(r["CONTROL"], mode.split("-")[-1])
                        self.assertEqual((r["WINDOWS"], r["WAVE"], r["STEP"]), ("45", "1", "1"))
                        self.assertEqual((r["COMPENSATION"], r["FLOW_CAP"]), ("0", "100"))
                        continue
                    self.assertTrue(all(r["WINDOWS"] == "1" for r in rows))
                    if mode.startswith("dial-hy2-wave-"):
                        b = mode.split("-")[3]
                        a = {"pair": "rapid", "direct": "credit"}.get(mode.split("-")[-1], "stock")
                        if b == "pulse":
                            a = "rapid"
                        self.assertEqual([r["CONTROL"] for r in rows], [a, b, b, a, a, b])
                        for r in rows:
                            self.assertEqual((r["WAVE"], r["FLOW"], r["STREAMS"]), ("1", "3", "1"))
                            self.assertEqual((r["BRUTAL_MBPS"], r["FLOW_CAP"]), ("60", "100"))
                            self.assertEqual(r["STEP"], "0" if mode.endswith("steady") else "1")
                            self.assertEqual(r["RESTORE"], "65" if mode.endswith("narrow") else "100")
                            self.assertEqual(r["COMPENSATION"], "0" if mode.endswith("fixed") else "1")
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                        continue
                    self.assertTrue(all(r["WAVE"] == "0" for r in rows))
                    if mode.startswith(("dial-hy2-ste", "dial-hy2-fixed")):
                        self.assertEqual([r["CONTROL"] for r in rows],
                                         "stock adaptive adaptive stock stock adaptive".split())
                        for r in rows:
                            self.assertEqual(r["FLOW"], "3")
                            self.assertEqual(r["FLOW_CAP"], "100")
                            self.assertEqual(r["COMPENSATION"], "0" if "-fixed" in mode else "1")
                            self.assertEqual(r["STEP"], "0" if mode.endswith("steady") else "1")
                            self.assertEqual(r["BRUTAL_MBPS"], "60")
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                        continue
                    if mode.startswith("dial-hy2-flow-"):
                        self.assertEqual([r["RESERVE"] for r in rows], "stock warm warm stock stock warm".split())
                        for r in rows:
                            warm = r["RESERVE"] == "warm"
                            self.assertEqual(r["FLOW"], "2")
                            self.assertEqual(r["STREAMS"], "1")
                            self.assertEqual(r["GROUP"], "recovery" if warm else "off")
                            self.assertEqual(r["METER"], "mapped" if warm else "stock")
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("loss") else "0%")
                        continue
                    if mode.startswith("hy2-flow"):
                        capped = mode.startswith(("hy2-flow-cap", "hy2-flow-paced"))
                        cc = capped or mode.startswith("hy2-flow-cc")
                        rate = 85 if "-paced" in mode else 0
                        self.assertEqual([r["STREAMS"] for r in rows], list("111111" if cc else "144114"))
                        self.assertEqual([int(r["BRUTAL_MBPS"]) for r in rows],
                                         [60, rate, rate, 60, 60, rate] if cc else [60]*6)
                        for r in rows:
                            self.assertEqual(r["FLOW_CAP"], "100" if capped else "0")
                            self.assertEqual(r["FLOW"], "3" if cc or "-long" in mode else "1")
                            self.assertEqual(r["LAYER"], "hysteria")
                            self.assertEqual(r["EXIT_EDGE"], "1")
                            self.assertEqual(r["EXIT_DELAY"], "10" if mode.endswith("short") else "20")
                            self.assertEqual(r["ACCESS_DELAY"], "20")
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                        continue
                    self.assertTrue(all(r["FLOW"] == "0" for r in rows))
                    if mode.startswith("dial-hy2-joint-"):
                        variant = mode.split("-")[-1]
                        if variant in ("rhythm", "silent", "broken"):
                            self.assertEqual([r["GROUP"] for r in rows], "join cadence cadence join join cadence".split())
                            self.assertTrue(all(r["JOINT"] == variant and r["LEAD"] == "120" and
                                                r["METER"] == "mapped" and r["RESERVE"] == "warm" for r in rows))
                            continue
                        if variant in ("repair", "spacing", "peer"):
                            shapes = {"repair": ["failure", "late"], "spacing": ["quiet", "regular", "resume"],
                                      "peer": ["peer"]}[variant]
                            self.assertEqual([r["JOINT"] for r in rows], [s for s in shapes for _ in range(6)])
                            order = "observed recovery recovery observed observed recovery".split()
                            if "-join-" in mode:
                                order = "recovery join join recovery recovery join".split()
                            self.assertEqual([r["GROUP"] for r in rows], order*len(shapes))
                            for r in rows:
                                self.assertEqual(r["RESERVE"], "cut" if variant == "repair" else "warm")
                                self.assertEqual(r["METER"], "mapped")
                                self.assertEqual(r["LEAD"], "120")
                            continue
                        if variant == "cut":
                            self.assertEqual([r["RESERVE"] for r in rows], "warm cut cut warm warm cut".split())
                            self.assertTrue(all(r["JOINT"] == "cut" and r["GROUP"] == "observed" and
                                                r["LEAD"] == "120" and r["METER"] == "mapped" for r in rows))
                            continue
                        if "-long-" in mode:
                            arms = ["observed" if variant == "observed" else "both"]
                            shapes = ["long"]
                        elif variant == "feedback":
                            arms = "both eager observed eager observed both observed both eager".split()*3
                            shapes = ["periodic"]*9 + ["sparse"]*9 + ["double"]*9
                        elif variant == "boundary":
                            arms = "both eager eager both both eager".split()
                            shapes = [variant]*6
                        else:
                            arms = "base ingress both exit exit both ingress base ingress exit base both".split()
                            shapes = [variant]*12
                        self.assertEqual([r["JOINT"] for r in rows], shapes)
                        self.assertTrue(all(r["SOAK_SECONDS"] == ("1800" if "-long-" in mode else "0")
                                            for r in rows))
                        for arm, r in zip(arms, rows, strict=True):
                            warm = arm not in ("base", "ingress")
                            group = arm if arm in ("observed", "eager") else ("adaptive" if warm else "off")
                            self.assertEqual(r["GROUP"], group)
                            self.assertEqual(r["LEAD"], "none" if arm in ("base", "exit") else "120")
                            self.assertEqual(r["RESERVE"], "warm" if warm else "stock")
                            self.assertEqual(r["METER"], "mapped" if warm else "stock")
                            self.assertEqual(r["TRIAL_SERVER"], "/tmp/test-core")
                            self.assertEqual(r["FIRST_WAVE"], "1")
                            self.assertEqual(r["LAYER"], "hysteria")
                            self.assertEqual(r["EXIT_EDGE"], "1")
                            self.assertEqual(r["HTTP_EXIT"], "0")
                        continue
                    self.assertTrue(all(r["JOINT"] == "off" for r in rows))
                    if mode == "hy2-lead-fault":
                        self.assertEqual([r["HTTP_EXIT"] for r in rows], list("011001"))
                        self.assertTrue(all(r["LEAD"] == "fault" and r["FIRST_WAVE"] == "1" for r in rows))
                        continue
                    if mode.startswith("hy2-lead-"):
                        self.assertEqual([r["LEAD"] for r in rows],
                                         "none 0 40 120 120 40 0 none 40 none 120 0".split())
                        for r in rows:
                            self.assertEqual(r["HTTP_EXIT"], "1" if mode.endswith("http") else "0")
                            self.assertEqual(r["FIRST_WAVE"], "1")
                            self.assertEqual(r["LAYER"], "hysteria")
                            self.assertEqual(r["EXIT_EDGE"], "1")
                            self.assertEqual(r["ACCESS_DELAY"], "20")
                            self.assertEqual(r["EXIT_DELAY"], "20")
                        continue
                    self.assertTrue(all(r["LEAD"] == "off" for r in rows))
                    if mode.startswith("hy2-first-"):
                        self.assertEqual([r["HTTP_EXIT"] for r in rows], list("011001"))
                        for r in rows:
                            self.assertEqual(r["FIRST_WAVE"], "1")
                            self.assertEqual(r["LAYER"], "hysteria")
                            self.assertEqual(r["EXIT_EDGE"], "1")
                            self.assertEqual(r["ACCESS_DELAY"], "10" if mode.endswith(("access", "both")) else "20")
                            self.assertEqual(r["EXIT_DELAY"], "10" if mode.endswith(("exit", "both")) else "20")
                        continue
                    self.assertTrue(all(r["FIRST_WAVE"] == "0" and r["ACCESS_DELAY"] == "20" for r in rows))
                    if mode.startswith("native-"):
                        expected = ["128", "1024", "1024", "128", "128", "1024"]
                        if mode == "native-aged":
                            expected = ["128", "128", "1024", "1024"]
                            self.assertEqual([r["CARRIER_LOSS"] for r in rows], list("1010"))
                            self.assertTrue(all(r["AGED"] == "1" for r in rows))
                        if mode == "native-cut":
                            expected = expected[:2]
                        if "soak" in mode:
                            expected = [mode.split("-")[-1]]
                        self.assertEqual([r["NATIVE"] for r in rows], expected)
                        for r in rows:
                            self.assertEqual(r["REQUESTS"], "7200" if "soak" in mode else "390")
                            self.assertEqual(r["CROSSLOAD"], "1" if mode in ("native-mixed", "native-weak") else "0")
                            self.assertEqual(r["WS_MUX"], "1")
                            self.assertEqual(r["EARLY"], "1")
                            self.assertEqual(r["LOSS"], "0.25%" if mode == "native-weak" else "0%")
                        continue
                    self.assertTrue(all(r["NATIVE"] == "0" for r in rows))
                    if mode.startswith(("jitter-", "double-")):
                        case = mode.split("-")[-1]
                        for row, arm in zip(rows, "011001", strict=True):
                            self.assertEqual(row["BACKUP"], "1")
                            self.assertEqual(row["SPIKES"], "2" if mode.startswith("double-") else "1")
                            self.assertEqual(row["JITTER"], "limited" if arm == "1" or case == "backup" else "normal")
                            self.assertEqual(row["EARLY"], arm if case == "backup" else "1")
                            self.assertEqual(row["REPLACE_PEER"], "0" if case == "healthy" else "1")
                            self.assertEqual(row["LOSS"], "0%" if case == "loss" else "0.25%")
                        continue
                    self.assertTrue(all(row["JITTER"] == "off" for row in rows))
                    if mode.startswith("dial-hy2-group"):
                        soak = mode.endswith("soak")
                        if mode == "dial-hy2-group":
                            expected = "single eager adaptive adaptive single eager eager adaptive single".split()
                            self.assertEqual([r["PATTERN"] for r in rows], ["17"]*3+["43"]*3+["77"]*3)
                        else:
                            expected = ["single" if "single" in mode else "adaptive"] if soak else "single adaptive adaptive single single adaptive".split()
                            self.assertTrue(all(r["PATTERN"] == "0" for r in rows))
                        self.assertEqual([r["GROUP"] for r in rows], expected)
                        for r in rows:
                            self.assertEqual(r["LOSS"], "0.25%" if mode.endswith("weak") else "0%")
                            self.assertEqual(r["METER"], "mapped")
                            self.assertEqual(r["RESERVE"], "cut" if mode.endswith("cut") else "warm")
                            self.assertEqual(r["LAYER"], "hysteria")
                            self.assertEqual(r["PLAIN_PATH"], "1")
                            self.assertEqual(r["EXIT_DELAY"], "20")
                            self.assertEqual(r["SOAK_SECONDS"], "1800" if soak else "0")
                        continue
                    self.assertTrue(all(r["GROUP"] == "off" for r in rows))
                    if mode == "dial-hy2-overlap":
                        r, = rows
                        self.assertEqual(r["METER"], "append")
                        self.assertEqual(r["RESERVE"], "warm")
                        self.assertEqual(r["LAYER"], "hysteria")
                        self.assertEqual(r["SOAK_SECONDS"], "0")
                        continue
                    if mode == "dial-hy2-predict":
                        self.assertEqual([r["DEMAND"] for r in rows],
                                         "eager adaptive predict predict eager adaptive adaptive predict eager".split())
                        self.assertEqual([r["PATTERN"] for r in rows], ["17"]*3+["43"]*3+["77"]*3)
                        self.assertTrue(all(r["METER"] == "mapped" for r in rows))
                        continue
                    if mode == "dial-hy2-demand":
                        self.assertEqual([r["DEMAND"] for r in rows],
                                         "eager adaptive strict strict eager adaptive adaptive strict eager".split())
                        for r in rows:
                            self.assertEqual(r["METER"], "mapped")
                            self.assertEqual(r["RESERVE"], "warm")
                            self.assertEqual(r["LAYER"], "hysteria")
                        continue
                    self.assertTrue(all(r["DEMAND"] == "off" for r in rows))
                    if mode.startswith("dial-hy2-"):
                        methods = ["stock", "append", "mapped", "mapped", "stock", "append",
                                   "append", "mapped", "stock"] if mode == "dial-hy2-meter" else [mode.split("-")[-1]]
                        self.assertEqual([r["METER"] for r in rows], methods)
                        for r in rows:
                            self.assertEqual(r["RESERVE"], "stock" if r["METER"] == "stock" else "warm")
                            self.assertEqual(r["SOAK_SECONDS"], "0" if mode == "dial-hy2-meter" else "1800")
                            self.assertEqual(r["LAYER"], "hysteria")
                            self.assertEqual(r["EXIT_DELAY"], "20")
                            self.assertEqual(r["PLAIN_PATH"], "1")
                        continue
                    self.assertTrue(all(r["METER"] == "off" for r in rows))
                    if mode.startswith("dial-"):
                        expected = ["stock", "warm", "warm", "stock", "stock", "warm"]
                        if mode == "dial-bounded-http":
                            self.assertEqual([r["RESERVE"] for r in rows], expected)
                            self.assertTrue(all(r["PATH_PAIR"] == "3" and r["HTTP_EXIT"] == "1" and
                                                r["EXIT_EDGE"] == "1" and r["LAYER"] == "hysteria" for r in rows))
                            continue
                        if mode in ("dial-paths", "dial-combined-paths", "dial-ledger-paths", "dial-bounded-paths"):
                            paired = {"dial-combined-paths": "1", "dial-ledger-paths": "2", "dial-bounded-paths": "3"}.get(mode, "0")
                            self.assertTrue(all(r["PATH_PAIR"] == paired for r in rows))
                            self.assertEqual([r["RESERVE"] for r in rows], expected*3)
                            for i, r in enumerate(rows):
                                self.assertEqual(r["PLAIN_PATH"], "1")
                                self.assertEqual(r["LAYER"], ("hysteria", "reality", "websocket")[i//6])
                                self.assertEqual(r["EXIT_EDGE"], "0" if i//6 == 1 else "1")
                                self.assertEqual(r["WS_MUX"], "0")
                                self.assertEqual(r["EARLY"], "0")
                            continue
                        if mode == "dial-cut":
                            expected = ["cut"]
                        if mode == "dial-pairs":
                            expected *= 2
                        if "soak" in mode:
                            expected = [mode.split("-")[-1]]
                        self.assertEqual([r["RESERVE"] for r in rows], expected)
                        for i, r in enumerate(rows):
                            self.assertEqual(r["EXIT_DELAY"], "10" if mode == "dial-cut" or i >= 6 else "20")
                            self.assertEqual(r["LOSS"], "0.25%" if mode == "dial-weak" else "0%")
                            self.assertEqual(r["TRIAL_SERVER"], "/tmp/test-core")
                            self.assertEqual(r["SOAK_SECONDS"], "1800" if "soak" in mode else "0")
                            self.assertEqual(r["RESERVE_BURST"], str(int(mode == "dial-burst")))
                            self.assertEqual(r["NATIVE_CLIENT"], "")
                        continue
                    if mode.startswith("reserve-"):
                        expected = ["cut"] if mode == "reserve-cut" else [
                            "stock", "warm", "warm", "stock", "stock", "warm"]
                        self.assertEqual([r["RESERVE"] for r in rows], expected)
                        for row in rows:
                            self.assertEqual(row["EXIT_DELAY"], "20" if mode == "reserve-long" else "10")
                            self.assertEqual(row["LOSS"], "0%")
                            self.assertEqual(row["ROLLOVER"], "4")
                            for key in ("EARLY", "MIXED", "EXIT_EDGE", "WS_MUX"):
                                self.assertEqual(row[key], "1")
                        continue
                    self.assertTrue(all(row["RESERVE"] == "off" for row in rows))
                    if mode.startswith("rto-"):
                        for row, seed, arm in zip(rows, [17,17,43,43,77,77], "011001", strict=True):
                            self.assertEqual(row["RTO"], mode[4:])
                            self.assertEqual(row["FLOOR"], str(int(arm)*60000))
                            self.assertEqual(row["SEED"], str(seed))
                            self.assertEqual(row["LOSS"], "1%" if mode in ("rto-mixed", "rto-paired") else "3%")
                            for key in ("EARLY", "EXIT_EDGE", "MIXED", "WS_MUX"):
                                self.assertEqual(row[key], "1")
                        continue
                    self.assertTrue(all(row["RTO"] == "off" for row in rows))
                    if mode.startswith("rollover-"):
                        row, = rows
                        self.assertEqual(row["ROLLOVER"], mode[-1])
                        self.assertEqual(row["WS_MUX"], "1")
                        self.assertEqual(row["EARLY"], "1")
                        self.assertEqual(row["DUAL"], "off")
                        self.assertEqual(row["EXIT_EDGE"], "1")
                        continue
                    self.assertTrue(all(row["ROLLOVER"] == "0" for row in rows))
                    if mode.startswith("backup-"):
                        for row, arm in zip(rows, "011001", strict=True):
                            self.assertEqual(row["EARLY"], arm)
                            self.assertEqual(row["BACKUP"], "1")
                            self.assertEqual(row["CYCLES"], "1")
                            self.assertEqual(row["SECONDARY"], "reuse")
                            self.assertEqual(row["REPLACE_PEER"], "1")
                            self.assertEqual(row["FREQ"], "10" if mode == "backup-busy" else "4")
                            self.assertEqual(row["LOSS"], "0.25%" if mode == "backup-weak" else "0%")
                        continue
                    self.assertTrue(all(row["BACKUP"] == "0" for row in rows))
                    if mode.startswith(("recovery-", "mixed-recovery-")):
                        row, = rows
                        self.assertEqual(row["SECONDARY"], mode.split("-")[-1])
                        self.assertEqual(row["DELAY"], "mixed" if mode.startswith("mixed-") else "off")
                        self.assertEqual(row["CYCLES"], "45")
                        self.assertEqual(row["LEARN"], "1")
                        self.assertEqual(row["FREQ"], "4")
                        self.assertEqual(row["BREAKER"], "passive")
                        self.assertEqual(row["REPLACE_PEER"], "1")
                        continue
                    self.assertTrue(all(row["CYCLES"] == "1" for row in rows))
                    if mode.startswith("delayed-"):
                        for row, arm in zip(rows, "011001", strict=True):
                            self.assertEqual(row["DELAY"], "grace" if arm == "1" else "strict")
                            self.assertEqual(row["SECONDARY"], "reuse")
                            self.assertEqual(row["LEARN"], "1")
                            self.assertEqual(row["REPLACE_PEER"], str(int(mode == "delayed-fault")))
                        continue
                    if mode.startswith("secondary-"):
                        for row, arm in zip(rows, "011001", strict=True):
                            self.assertEqual(row["SECONDARY"], "reuse" if arm == "1" else "plain")
                            self.assertEqual(row["BREAKER"], "passive")
                            self.assertEqual(row["REPLACE_PEER"], "1")
                            self.assertEqual(row["LEARN"], "1")
                            self.assertEqual(row["FREQ"], "10" if "busy" in mode else "4")
                        continue
                    if mode.startswith(("breaker-", "adaptive-")):
                        for row, arm in zip(rows, "011001", strict=True):
                            self.assertEqual(row["BREAKER"], "passive" if arm == "1" else "control")
                            self.assertEqual(row["LEARN"], str(int(mode.startswith("adaptive-"))))
                            self.assertEqual(row["FREQ"], "10" if "busy" in mode else "4")
                            self.assertEqual(row["REPLACE_PEER"], str(int("loss" in mode or "busy" in mode)))
                            self.assertEqual(row["LOSS"], "0.25%" if "weak" in mode else "0%")
                        continue
                    if mode.startswith("dual-"):
                        arms = {
                            "dual-client-only": "1", "dual-keepalive-check": "1",
                            "dual-fast-recover": "01", "dual-recover": "01", "dual-short-recover": "01",
                        }.get(mode, "011001")
                        for row, arm in zip(rows, arms, strict=True):
                            quic = mode not in ("dual-idle", "dual-mixed", "dual-weak")
                            self.assertEqual(row["REPLACE_PEER"], str(int(mode.endswith("-recover"))))
                            self.assertEqual(row["DUAL"], "hy2" if quic or arm == "1" else "ws")
                            self.assertEqual(row["WS_MUX"], str(int(row["DUAL"] == "ws")))
                            self.assertEqual(row["BURST"], str(int(quic or mode == "dual-idle")))
                            self.assertEqual(row["LOSS"], "0.25%" if mode == "dual-weak" else "0%")
                            if mode.startswith("dual-fast"):
                                self.assertEqual(row["FAST"], "exit")
                                self.assertEqual(row["FAST_CLIENT"], arm)
                                self.assertEqual(row["QUIC_IDLE"], "default")
                            elif quic:
                                expected = "client" if len(arms) == 1 else ("both" if arm == "1" else "default")
                                if arm == "1" and mode in ("dual-recover", "dual-keepalive", "dual-keepalive-check"):
                                    expected = "keepalive"
                                if arm == "1" and mode.startswith("dual-short"):
                                    expected = "short"
                                self.assertEqual(row["QUIC_IDLE"], expected)
                        continue
                    if mode.startswith("hybrid-window"):
                        for row, arm in zip(rows, "011001", strict=True):
                            self.assertEqual(row["HYBRID"], "1")
                            self.assertEqual(row["PREREAD"], "2048" if arm == "1" else "256")
                            self.assertEqual(row["LARGE"], "4" if "four" in mode else "1")
                        continue
                    if mode.startswith("hybrid"):
                        arms = {"hybrid-fault": "11", "hybrid-soak": "1"}.get(mode, "011001")
                        for row, arm in zip(rows, arms, strict=True):
                            self.assertEqual(row["HYBRID"], arm)
                            if "4m" in mode:
                                self.assertEqual(row["PREREAD"], "4096" if arm == "1" else "64")
                            if "large" in mode or "4m" in mode:
                                self.assertEqual(row["PACED"], "80")
                                self.assertEqual(row["LARGE"], "4" if "four" in mode else "1")
                            self.assertEqual(row["H2_SPLIT"], arm)
                            self.assertEqual(row["LAYER"], "h2" if arm == "1" else "websocket")
                            self.assertEqual(row["LOSS"], "0.25%" if "weak" in mode else "0%")
                        continue
                    if mode in ("h2-base", "h2-split-soak", "h2-bound-soak"):
                        row, = rows
                        self.assertEqual(row["PACED"], "1800")
                        self.assertEqual(row["H2_PAIR"], "1")
                        self.assertEqual(row["H2_BOUND"], "4" if "bound" in mode else "0")
                        self.assertEqual(row["H2_SINGLE"], "1" if "split" in mode else "0")
                        self.assertEqual(row["LAYER"], "websocket" if "base" in mode else "h2")
                        continue
                    if mode in ("h2-split-fault", "h2-bound-fault"):
                        self.assertEqual([r["CUT_BULK"] for r in rows], ["0", "1"])
                        self.assertTrue(all(r["H2_SPLIT"] == "1" for r in rows))
                        continue
                    if mode == "h2-fault":
                        self.assertEqual([r["H2_SINGLE"] for r in rows], ["0", "0", "1"])
                        self.assertTrue(all(r["CUT_TLS"] == "1" for r in rows))
                        continue
                    for row, arm in zip(rows, "011001", strict=True):
                        self.assertEqual(row["LOSS"], "0.25%" if "weak" in mode else "0%")
                        if mode.startswith("h2-bound"):
                            self.assertEqual(row["H2_BOUND"], "4" if arm == "1" else "0")
                            self.assertEqual(row["H2_SINGLE"], "0" if arm == "1" else "1")
                            self.assertEqual(row["H2_SPLIT"], "1")
                        elif mode.startswith("combined"):
                            self.assertEqual(row["WS_MUX"], arm)
                            self.assertEqual(row["FAST_CLIENT"], arm)
                            self.assertEqual(row["STREAMS"], "16" if "wide" in mode else "4")
                        else:
                            self.assertEqual(row["PREREAD"], "256" if arm == "1" else "64")
                            single = "single" in mode or "split" in mode
                            self.assertEqual(row["H2_SINGLE"], arm if single else "0")
                            self.assertEqual(row["H2_SPLIT"], arm if "split" in mode else "0")
                            h2 = mode == "h2-window" or arm == "1"
                            self.assertEqual(row["LAYER"], "h2" if h2 else "websocket")
