from pathlib import Path
import unittest

from bench_ws_fixed import DOWNSTREAM
from check_ws_duplex import links
from check_ws_phases import order
from check_ws_upstream import DOWN_QUEUES, LIMITS, flow_limit_count, leaf_counts
from test_ws_duplex import settings


class DownstreamTests(unittest.TestCase):
    def test_balanced(self):
        source = Path(__file__).with_name("bench_ws_duplex_guest.sh").read_text()
        self.assertEqual(set(DOWNSTREAM), set(DOWN_QUEUES))
        for i in range(4):
            self.assertIn(f'downstream-{i}) order="{" ".join(order(i, DOWNSTREAM))}"', source)
            self.assertCountEqual([order(j, DOWNSTREAM)[i] for j in range(4)], DOWNSTREAM)
        for index in (0, 1):
            pair = tuple(LIMITS)[::1 if not index else -1]
            self.assertIn(f'limits-{index}|limits-{index+2}) order="{" ".join(pair)}"', source)

    def test_fq_limits_are_not_interchangeable(self):
        q = settings()
        opts = dict(limit=1000, flow_limit=1000, buckets=1024, quantum=3028, initial_quantum=15140)
        q["32:"] = dict(kind="fq", parent="31:1", options=opts)
        links(q, "fq")
        with self.assertRaises(ValueError):
            links(q, "hostfq")
        opts.update(limit=10000, flow_limit=100)
        links(q, "hostfq")
        with self.assertRaises(ValueError):
            links(q, "fq")
        opts["nopacing"] = None
        with self.assertRaises(ValueError):
            links(q, "hostfq")

    def test_down_only(self):
        q = settings()
        q["32:"] = dict(kind="fq_codel", parent="31:1", options=dict(
            flows=1024, limit=1000, quantum=1514, target=5000, interval=10000000))
        links(q, "down-long")
        for name in ("down", "up", "up-long", "fair", "both", "fifo", "fq"):
            with self.assertRaises(ValueError):
                links(q, name)

    def test_drop_attribution(self):
        start = dict(kind="fq", drops=5, flows_plimit=2)
        end = dict(kind="fq", drops=12, flows_plimit=9)
        self.assertEqual(flow_limit_count((start, end)), 7)
        with self.assertRaises(ValueError):
            flow_limit_count((start, dict(end, flows_plimit=10)))

    def test_fq_flow_gauge_is_not_activation_counter(self):
        start = dict(kind="fq", flows=77, drops=1)
        end = dict(kind="fq", flows=36, drops=4)
        self.assertEqual(leaf_counts((start, end)), (3, None))
        with self.assertRaises(ValueError):
            leaf_counts((start, dict(end, flows=0)))
