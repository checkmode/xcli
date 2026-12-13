import json
import unittest

from bench_ws_direction import sequence
from check_ws_direction import rate, read_pair
from check_ws_nginx import edge_config


class DirectionTests(unittest.TestCase):
    def test_counterbalanced(self):
        for rep in range(3):
            modes = sequence(rep)
            for start in range(0, 16, 4):
                self.assertCountEqual(modes[start:start+4], ["idle", "D", "U", "DU"])
            for i in range(4):
                self.assertCountEqual(modes[i::4], ["idle", "D", "U", "DU"])

    def test_rates_per_direction(self):
        windows = [{"mode": "U", "bulk": [[1, 1001]]},
                   {"mode": "DU", "bulk": [[2, 2002], [1, 501]]}]
        self.assertEqual(rate(windows, "D"), 16.777)
        self.assertEqual(rate(windows, "U"), 44.739)

    def test_only_listener_changes(self):
        base = edge_config("/tmp")
        self.assertNotIn("sndbuf", base)
        for option, text in [("send", " sndbuf=640k"), ("receive", " rcvbuf=768k"),
                             (True, " sndbuf=384k rcvbuf=384k"), ("wide", " sndbuf=640k rcvbuf=768k")]:
            cfg = edge_config("/tmp", option)
            self.assertEqual(cfg.count(text), 1)
            self.assertEqual(cfg.replace(text, ""), base)

    def test_wrong_profile(self):
        header = dict(rep=0, bounded=False, wide=True, limits=[2097152, 2097152],
                      calibration=[1310720, 1572864])
        text = "\n".join([json.dumps(header)] + ["{}"] * 199 + [
            "qdisc netem 20: parent 1:2 limit 1000 delay 20ms loss 0.25% rate 100Mbit", "FINISHED"])
        with self.assertRaisesRegex(ValueError, "scenario"):
            read_pair(text, 0)


if __name__ == "__main__":
    unittest.main()
