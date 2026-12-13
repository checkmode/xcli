import json
import unittest

from check_ws_soak import check, summary


class SoakChecks(unittest.TestCase):
    def setUp(self):
        usage = {k: [1, 100] for k in ("nginx", "xray", "mihomo")}
        self.begin = dict(cold_ms=220, hz=100, page=4096, usage=usage)
        self.window = dict(tick=0, bulk=[[1, 1001], [0, 2000]],
                           short=[[0, 50], [1, 550]] + [[0, 100]] * 18,
                           heart=[42] * 10, heart_lag=[1] * 10, usage=[usage] * 10)
        self.end = dict(elapsed=10.05, usage={k: [101, 200] for k in usage})
        self.final = dict(enabled=True, verified=23, counters=dict(packets=900, drops=2, retrans=1))

    def serial(self):
        return "\r\n".join([*(json.dumps(r) for r in (self.begin, self.window, self.end, self.final)),
                            "qdisc netem 20: parent 1:2 limit 1000 delay 20ms loss 0.25% rate 100Mbit",
                            " Sent 8617513 bytes 901 pkt (dropped 2, overlimits 0 requeues 0)", "FINISHED"])

    def test_accounting(self):
        result = summary(check(self.serial(), 10, True))
        self.assertEqual(result["short"], [100, 100, 550, 550])
        self.assertEqual(result["second"][0], 550)
        self.assertEqual(result["over500"], 1)
        self.assertEqual(result["down"], 33.554)
        self.assertEqual(result["up"], 16.777)
        self.assertEqual(result["cpu"]["xray"], 1)
        self.assertEqual(result["rss"], 2.344)

    def test_legacy_requires_explicit_mode(self):
        del self.window["heart_lag"]
        with self.assertRaises(ValueError):
            check(self.serial(), 10, True)
        self.assertNotIn("heart_lag", summary(check(self.serial(), 10, True, legacy=True)))

    def test_heartbeat_delay(self):
        self.window["heart_lag"][4] = 50
        with self.assertRaises(ValueError):
            check(self.serial(), 10, True)

    def test_duration(self):
        self.end["elapsed"] = 9.99
        with self.assertRaises(ValueError):
            check(self.serial(), 10, True)

    def test_incomplete_soak(self):
        with self.assertRaises(ValueError):
            check(self.serial(), 1800, True)

    def test_missing_heartbeat(self):
        self.window["heart"].pop()
        with self.assertRaises(ValueError):
            check(self.serial(), 10, True)

    def test_profile(self):
        with self.assertRaises(ValueError):
            check(self.serial(), 10, False)

    def test_exit_count(self):
        self.final["verified"] -= 1
        with self.assertRaises(ValueError):
            check(self.serial(), 10, True)

    def test_bad_time(self):
        self.window["short"][0][1] = float("nan")
        with self.assertRaises(ValueError):
            check(self.serial(), 10, True)

    def test_crash(self):
        with self.assertRaises(ValueError):
            check(self.serial().replace("FINISHED", "Traceback"), 10, True)


if __name__ == "__main__":
    unittest.main()
