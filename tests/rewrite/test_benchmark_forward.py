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
