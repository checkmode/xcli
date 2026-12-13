import socket
import unittest
from unittest.mock import patch

import benchmark_forward as bench

from benchmark_forward import timed_payload
from check_flow import CC_ORDER, LONG_VOLUME, CHAIN_ORDER, ORDER, TICK, VOLUME, compare, event as check_event


def fixture(width):
    events = []
    for op in "du":
        beats = [[i*TICK, i*TICK+80_000_000] for i in range(80)]
        times = [0, 100, 200, 300, 400, 500, 600]
        streams = [[t*10**6 for t in times] for _ in range(width)]
        events.append(dict(op=op, beats=beats, streams=streams))
    snapshot = {name: dict(cpu=0, rss_kib=1024, fds=1) for name in ("client", "core")}
    return dict(layer="hysteria", width=width, rate=60, bytes_per_stream=VOLUME//width,
                loss="0%", exit_rtt_ms=40, packets=100, throttles=0, resources=[snapshot]*15,
                elapsed_ns=40*10**9, events=events)


class Flow(unittest.TestCase):
    def test_equal_payload_and_ack(self):
        report = compare(list(map(fixture, ORDER)), "0%")
        self.assertEqual(report["gain_pct"], [dict(d=0, u=0)]*3)
        first = report["results"][0]["u"]
        self.assertEqual(first["mbps"], 55.924)
        self.assertEqual(first["receive_mbps"], 83.886)
        self.assertEqual(first["quarters_ms"], [100, 200, 300, 400])
        self.assertEqual(first["tail_ms"], 100)
        self.assertEqual(first["active_ms"], [80]*3)

    def test_reject_incomparable_samples(self):
        rows = list(map(fixture, ORDER))
        with self.assertRaises(ValueError):
            compare(rows, "0.25%")
        with self.assertRaises(ValueError):
            compare(rows, "0%", exit_rtt=20)
        with self.assertRaises(ValueError):
            compare(rows[::-1], "0%")
        for key in ("beats", "streams"):
            items = rows[1]["events"][1][key]
            last = items.pop()
            with self.assertRaises(ValueError):
                compare(rows, "0%")
            items.append(last)
        rows[0]["events"][0]["streams"][0][4] = 1
        with self.assertRaises(ValueError):
            compare(rows, "0%")

    def test_chain_includes_all_setup_and_spares(self):
        rows = []
        for arm in CHAIN_ORDER:
            warm = arm == "warm"
            r = fixture(1)
            stats = dict(hit=4, miss=3, stale=2, prepared=6, failed=0, cut=0) if warm else {}
            r.update(accepts=9 if warm else 7, outbound=dict(
                layer="hysteria", direct=False, digest="a"*64, exit_rtt_ms=40,
                brutal_mbps=60, soak=0, reserve=arm, stats=stats,
                meter="mapped" if warm else "stock", group="recovery" if warm else None))
            for e in r["events"]:
                e["streams"] = [[0, 100_000_000, 200_000_000] +
                                [t+201_000_000 for t in e["streams"][0]]]
            rows.append(r)
        report = compare(rows, "0%", "a"*64)
        self.assertEqual(report["results"][0]["d"]["elapsed_ms"], 801)
        self.assertEqual(report["results"][0]["u"]["data_mbps"], 55.924)
        with self.assertRaises(ValueError):
            compare(rows, "0%")
        with self.assertRaises(ValueError):
            compare(rows, "0%", "b"*64)
        rows[1]["accepts"] -= 1
        with self.assertRaises(ValueError):
            compare(rows, "0%", "a"*64)

    def test_long_payload_and_cc(self):
        for mode, order in (("long", ORDER), ("cc", CC_ORDER)):
            rows = []
            for arm in order:
                width = arm if mode == "long" else 1
                row = fixture(width)
                row.update(bytes_per_stream=LONG_VOLUME//width, rate=arm if mode == "cc" else 60)
                for event in row["events"]:
                    event["streams"] = [[0, 10**6] +
                        [i*10**7 for i in range(j+1, 257, width)] + [257*10**7]
                        for j in range(width)]
                rows.append(row)
            with self.assertRaises(ValueError):
                compare(rows, "0%")
            report = compare(rows, "0%", mode=mode)
            self.assertEqual(report["arms"][1]["d"]["active"], 33)
            self.assertEqual(report["arms"][0]["u"]["echo_ms"]["p95"], 80)
            for r in report["results"]:
                self.assertEqual(r["d"]["middle_mbps"], 209.715)
                self.assertEqual(r["d"]["middle_ms"], [80]*5)
                self.assertEqual(r["u"]["max_gap_ms"], 10)
            if mode == "cc":
                for row in rows:
                    row.update(cap_mbps=100, queues={
                        k: dict(packets=50000, drops=1, bytes=LONG_VOLUME) for k in ("20:", "40:")})
                compare(rows, "0%", mode="cap")
                with self.assertRaises(ValueError):
                    compare(rows, "0%", mode="cc")
                for r in rows:
                    r["rate"] = r["rate"] or 85
                compare(rows, "0%", mode="paced")
                with self.assertRaises(ValueError):
                    compare(rows, "0%", mode="cap")
                for r, rate in zip(rows, order):
                    r["rate"] = rate
                rows[2]["queues"]["40:"]["bytes"] -= 1
                with self.assertRaises(ValueError):
                    compare(rows, "0%", mode="cap")
                for row in rows:
                    del row["queues"], row["cap_mbps"]
            rows[1]["events"][0]["streams"][0].pop(2)
            with self.assertRaises(ValueError):
                compare(rows, "0%", mode=mode)

    def test_aggregate_progress_with_staggered_streams(self):
        sample = fixture(4)["events"][0]
        # Each stream completes its entire payload before the next one starts.
        sample["streams"] = [[0, 10**6] +
                             [i*10**7 for i in range(start, start+64)] + [257*10**7]
                             for start in (193, 65, 1, 129)]
        stats = check_event(sample, 4, "d", sustained=True)
        self.assertEqual(stats["quarters_ms"], [639, 1279, 1919, 2559])
        self.assertEqual(stats["middle_mbps"], 209.715)

    def test_long_stream_sequence_and_integrity(self):
        with patch.multiple(bench, LONG_FLOW=True, FLOW_TOTAL=128, FLOW_CHUNK=32, PARALLEL=1):
            block = bytes(range(32))
            tx, rx = socket.socketpair()
            with tx, rx:
                bench.send_flow(tx, block)
                self.assertEqual(len(bench.read_flow(rx, block)), 5)
                for offset in (0, 33, 127):
                    data = bytearray(b"".join(bytes([0, i])+block[2:] for i in range(4)))
                    data[offset] ^= 1
                    left, right = socket.socketpair()
                    with left, right, self.assertRaises(RuntimeError):
                        left.sendall(data)
                        left.shutdown(socket.SHUT_WR)
                        bench.read_flow(right, block)

    def test_receiver_checks_every_quarter(self):
        payload = bytes(range(128))
        for offset in (0, 1, 32, 64, 127, None):
            tx, rx = socket.socketpair()
            with tx, rx:
                data = bytearray(payload)
                if offset is not None:
                    data[offset] ^= 1
                tx.sendall(data)
                tx.shutdown(socket.SHUT_WR)
                if offset is None:
                    self.assertEqual(len(timed_payload(rx, payload)), 5)
                else:
                    with self.assertRaises(RuntimeError):
                        timed_payload(rx, payload)
