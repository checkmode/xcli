import unittest

from check_ws_blackhole import fault, verify_exit
from test_ws_fixed import record


def queues(drops):
    q = dict(kind="netem", handle="50:", parent="1:5", bytes=0, packets=0, backlog=0, qlen=0,
             options={"limit": 1000, "loss-random": {"loss": 1, "correlation": 0},
                      "ecn": False, "gap": 0})
    return [{"before": {"50:": dict(q, drops=0)}}, {"queue": {"backlog": {"50:": 0}}},
            {"after": {"50:": dict(q, drops=drops)}}]


class BlackholeTests(unittest.TestCase):
    def test_isolation(self):
        for drops, policy in [(0, "base-on"), (176, "fast-on"), (1, "fast-guard-on")]:
            rows = queues(drops)
            self.assertEqual(fault(rows, policy, {"TCPSynRetrans": 177}), {"blocked": drops})
            self.assertEqual(rows[1]["queue"]["backlog"], {})
        for drops, policy in [(1, "base-on"), (0, "fast-on"), (12, "fast-on")]:
            with self.assertRaises(ValueError):
                fault(queues(drops), policy, {"TCPSynRetrans": 11})

    def test_no_accepted_syn_data(self):
        row = record()
        with self.assertRaises(ValueError):
            verify_exit(row, "fast-on", True, blocked=True)
        row["syn"] = 0
        verify_exit(row, "fast-on", True, blocked=True)
        with self.assertRaises(ValueError):
            verify_exit(row, "fast-on", True)

    def test_incorrect_loss(self):
        rows = queues(5)
        rows[0]["before"]["50:"]["options"]["loss-random"]["loss"] = .01
        with self.assertRaises(ValueError):
            fault(rows, "fast-on", {"TCPSynRetrans": 6})

    def test_supported_guard_must_actually_use_fast_open(self):
        row = record()
        row["syn"] = 174
        verify_exit(row, "fast-guard-on", True)
        for n in (0, 177):
            row["syn"] = n
            with self.assertRaises(ValueError):
                verify_exit(row, "fast-guard-on", True)

    def test_isolated_filter_and_pair_order(self):
        from pathlib import Path
        script = Path(__file__).with_name("bench_ws_duplex_guest.sh").read_text()
        self.assertIn('test "$$" = 1', script)
        self.assertIn('test "$(ls /sys/class/net)" = lo', script)
        self.assertIn('cycleon|cycleoff|blackhole|guardloss) bands=5', script)
        for order in ("fast-on fast-guard-on", "fast-guard-on fast-on"):
            self.assertIn(f'order="{order}"', script)

    def test_cached_cookie_on_first_connection(self):
        self.assertEqual(fault(queues(177), "fast-on", {"TCPSynRetrans": 177}), {"blocked": 177})
        with self.assertRaises(ValueError):
            fault(queues(175), "fast-on", {"TCPSynRetrans": 177})
