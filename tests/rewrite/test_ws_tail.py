import json
import unittest

from check_ws_tail import check, summarize, windows


class TailTest(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(rep=i // 2, enabled=i % 4 in (1, 2), samples_ms=list(range(1, 601)),
                          packets=9500, drops=23, retrans=21, cpu_s=2.5) for i in range(6)]

    def serial(self):
        return "\r\n".join([*map(json.dumps, self.rows),
                            "qdisc netem 20: parent 1:2 limit 1000 delay 20ms loss 0.25%",
                            " Sent 12345678 bytes 57000 pkt (dropped 138, overlimits 0 requeues 0)",
                            "FINISHED"])

    def test_nearest_rank_and_exceedances(self):
        rows = check(self.serial())
        self.assertEqual(summarize("a", rows[:1])[1:7], [600, 300, 570, 594, 600, 100])
        self.assertEqual(summarize("a", rows)[1:7], [3600, 300, 570, 594, 600, 600])

    def test_window_order(self):
        self.rows[2]["samples_ms"][0:100] = [800] * 100
        parts = list(windows(self.rows))
        self.assertEqual(len(parts), 18)
        self.assertEqual(parts[6], (1, 0, 99, 800))
        self.assertEqual(parts[7], (1, 100, 199, 199))

    def test_guest_exit(self):
        with self.assertRaises(ValueError):
            check(self.serial().replace("FINISHED", ""))

    def test_shape(self):
        with self.assertRaises(ValueError):
            check(self.serial().replace("0.25%", "0.5%"))

    def test_missing_trial(self):
        self.rows.pop()
        with self.assertRaises(ValueError):
            check(self.serial())

    def test_counter_overflow(self):
        self.rows[2]["drops"] += 1
        with self.assertRaises(ValueError):
            check(self.serial())

    def test_wrong_pair(self):
        self.rows[2]["enabled"] = False
        with self.assertRaises(ValueError):
            check(self.serial())

    def test_missing_sample(self):
        self.rows[4]["samples_ms"].pop()
        with self.assertRaises(ValueError):
            check(self.serial())


if __name__ == "__main__":
    unittest.main()
