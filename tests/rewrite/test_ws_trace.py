import unittest
from unittest.mock import patch

from bench_ws_fixed import FixedExit, pending
from check_ws_trace import attach, optimistic_bound, split


class TraceTests(unittest.TestCase):
    def test_matching_syn_sent_only(self):
        rows = ["header", "0: local 0100007F:480B 02", "1: local 0100007F:480B 01",
                "2: local 0100007F:4BF4 02"]
        self.assertEqual(pending(rows, 18443), 1)
        self.assertEqual(pending(rows, 19444), 1)
        self.assertEqual(pending(rows, 1), 0)

    def test_rank_bound_preserves_sample_size(self):
        self.assertEqual(optimistic_bound([100] * 18 + [200, 1200]), (200, 100, 50))
        self.assertEqual(optimistic_bound([100] * 18 + [200, 1000]), (200, 200, 0))

    def test_split(self):
        self.assertEqual(split([260, 261, 301, 341, 0, None], 1, [2, 381], 423),
                         ([1, 258, 1, 40, 40, 40, 42], 0, None))
        self.assertEqual(split([1260, 1261, 1301, 1341, 2, [751, 1, 0]], 1, [2, 1381], 1423)[1], 2)

    def test_bad_trace(self):
        for trace in ([1260, 1261, 1301, 1341, 0, None], [1260, 1261, 1301, 1341, 0, [740, 0, 0]],
                      [1260, 1261, 1301, 1341, 0, [752, 1, -1]], [260, 261, 250, 300, 0, None]):
            with self.assertRaises(ValueError):
                split(trace, 1, [2, 1381], 1423)
        with self.assertRaises(ValueError):
            attach([], [], [])

    @patch("bench_ws_fixed.recovery_stats", return_value={"TCPSynRetrans": 11})
    def test_overlap_and_reverse_arrival(self, _):
        fixed = FixedExit(False, False)
        fixed.active = {"a": [1, 2, 3, 4], "b": [2, 3, 4, 5]}
        fixed.traces = {0: 9, 1: 10}
        with patch("bench_ws_fixed.asyncio.get_running_loop") as loop:
            fixed.handles = {i: loop.return_value.call_later() for i in (0, 1)}
            fixed.received("b", 1)
            fixed.received("a", 0)
        for i in (0, 1):
            fixed.finish(i, 0)
        self.assertEqual(fixed.traces[0], [1000, 2000, 3000, 4000, 2, None])
        self.assertEqual(fixed.traces[1], [2000, 3000, 4000, 5000, 1, None])
        self.assertFalse(fixed.active or fixed.handles)
