from pathlib import Path
import unittest

from bench_ws_fixed import UPSTREAM
from check_ws_duplex import links
from check_ws_phases import order
from check_ws_upstream import QUEUES, leaf_counts, metrics, verify_stock
from test_ws_duplex import settings
from test_ws_fixed import record


class UpstreamTests(unittest.TestCase):
    def test_balanced(self):
        script = Path(__file__).with_name("bench_ws_duplex_guest.sh").read_text()
        self.assertEqual(set(UPSTREAM), set(QUEUES))
        for i in range(4):
            self.assertIn(f'upstream-{i}) order="{" ".join(order(i, UPSTREAM))}"', script)
            self.assertCountEqual([order(j, UPSTREAM)[i] for j in range(4)], UPSTREAM)

    def test_orientation_and_interval(self):
        q = settings()
        q["22:"] = dict(kind="fq_codel", parent="21:1", options=dict(
            flows=1024, limit=1000, quantum=1514, target=4999, interval=10000000))
        links(q, "up-long")
        for name in ("up", "down", "both", "fair", "fifo"):
            with self.assertRaises(ValueError):
                links(q, name)
        q["22:"]["options"]["interval"] = 100000
        links(q, "up")

    def test_flow_activity(self):
        start = dict(kind="fq_codel", drops=0, ecn_mark=0, new_flow_count=2, drop_overlimit=0)
        end = dict(start, drops=4, new_flow_count=50)
        self.assertEqual(leaf_counts((start, end)), (4, 48))
        for k, v in (("ecn_mark", 1), ("new_flow_count", 2), ("drop_overlimit", 1), ("drops", -1)):
            with self.assertRaises(ValueError):
                leaf_counts((start, dict(end, **{k:v})))
        with self.assertRaises(ValueError):
            leaf_counts((dict(kind="pfifo", drops=0), dict(kind="pfifo", drops=1)))

    def test_no_preparation(self):
        row = dict(record(), syn=0, tfo=False, support=False, expired=0, uploads={},
                   counts=dict.fromkeys("HMSPFC", 0))
        verify_stock(row, "flow-on", False)
        row["counts"]["P"] = 1
        with self.assertRaises(ValueError):
            verify_stock(row, "flow-on", False)

    def test_heart_selection(self):
        w = dict(n=1, mode="DU", bulk=[[0, 500], [0, 1000]], short=[[0, 150]] * 10)
        data = dict(windows=[w], heart=[900] * 8 + [40] * 8 + [800] * 8)
        self.assertEqual(metrics(data, ("DU",)), [67.109, 33.554, 150, 40])
