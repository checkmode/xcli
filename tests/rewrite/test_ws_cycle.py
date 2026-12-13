import os
from unittest import TestCase, mock

from bench_ws_cycle import Cycle, EDGES, toggle
from bench_ws_direction import sequence
from check_ws_cycle import edge_deltas


def fixture(mode):
    auth, syn, drops = 1, 0, 0
    result = []
    for i, traffic in enumerate(sequence(0) * 3):
        n = 10 + len(traffic.replace("idle", ""))
        auth += n
        if mode != "plain":
            if i < 4 or 12 <= i < 44:
                syn += n
            else:
                drops += n
        result.append(dict(edge=i+1, auth=auth, accepted=auth, drops=drops, syn=syn, time=8*i+7.01))
    return result


class CycleTests(TestCase):
    def test_schedule(self):
        self.assertEqual(EDGES, {4: True, 12: False, 44: True})
        for mode in ("plain", "off", "on", "adaptive"):
            with mock.patch.dict(os.environ, XCLI_LAB_TFO_GUARD=mode):
                for rep in range(4):
                    b = Cycle(rep)
                    self.assertEqual((b.seconds, b.count), (384, 529))
                    self.assertEqual(b.fixed_exit.enabled, mode != "plain")
                    self.assertEqual(b.modes, sequence(rep)*3)

    def test_disposable_only(self):
        with mock.patch("bench_ws_cycle.subprocess.run") as run:
            with mock.patch("os.getppid", return_value=3), self.assertRaises(RuntimeError):
                toggle(True)
            with mock.patch("os.getppid", return_value=1), mock.patch("os.listdir", return_value=["lo", "eth0"]):
                with self.assertRaises(RuntimeError):
                    toggle(False)
            run.assert_not_called()

    def test_totals(self):
        deltas = edge_deltas(fixture("off"), 0, "off")
        self.assertEqual(sum(d["drops"] for d in deltas), 132)
        self.assertEqual(sum(d["syn"] for d in deltas), 396)
        self.assertEqual(sum(d["syn"] for d in edge_deltas(fixture("plain"), 0, "plain")), 0)

    def test_attribution(self):
        for source, mode in (("off", "plain"), ("plain", "off"), ("plain", "adaptive")):
            with self.assertRaises(ValueError):
                edge_deltas(fixture(source), 0, mode)
        rows = fixture("off")
        for row in rows[5:]:
            row["drops"] -= 1
        edge_deltas(rows, 0, "adaptive")
        with self.assertRaises(ValueError):
            edge_deltas(rows, 0, "off")

    def test_invalid_snapshots(self):
        for i, key, delta in [(0,"time",1), (4,"syn",1), (14,"drops",1),
                              (17,"auth",-1), (1,"accepted",1), (12,"edge",1)]:
            rows = fixture("off")
            rows[i][key] += delta
            with self.assertRaises(ValueError):
                edge_deltas(rows, 0, "on")
        with self.assertRaises(ValueError):
            edge_deltas(fixture("off")[:-1], 0, "on")

    def test_scheduler_returns_end_usage(self):
        import asyncio
        expected = ({"nginx": [10, 20]}, 384.012)
        with mock.patch.dict(os.environ, XCLI_LAB_TFO_GUARD="adaptive"):
            b = Cycle(2)
        with mock.patch.object(b, "transitions", new_callable=mock.AsyncMock) as switch, \
             mock.patch("bench_ws_cycle.Congestion.schedule", new_callable=mock.AsyncMock,
                        return_value=expected) as traffic:
            self.assertEqual(asyncio.run(b.schedule(3, None, None)), expected)
            switch.assert_awaited_once_with(3)
            traffic.assert_awaited_once_with(3, None, None)
