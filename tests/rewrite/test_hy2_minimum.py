import unittest

from build_hy2_bbr_trace import overlay
from check_hy2_minimum import audit


class Minimum(unittest.TestCase):
    def setUp(self):
        self.row = dict(mode="bounded", pair=1, gap_seconds=[0.55, 0.81], ms=[3050, 260],
                        errors=0, timing_ok=True)
        self.events = [
            [0.5, "sample", 0, 0, 40000000, 0, 1],
            [10.501, "sample", 10001000000, 40000000, 42000000, 1, 0],
            [10.501, "enter", 0, 42000000, 0, 1, 0],
            [10.77, "exit", 269000000, 42000000, 0, 0, 0],
        ]

    def test_overlap(self):
        result = audit(self.events, 10, self.row)
        self.assertEqual(result["overlap_ms"], 220)
        self.assertEqual(result["due"], 10.5)

    def test_quiescent(self):
        self.events[1][-1] = 1
        self.assertEqual(audit(self.events[:2], 10, self.row)["intervals"], [])
        with self.assertRaises(ValueError):
            audit(self.events, 10, self.row)

    def test_malformed(self):
        for bad in ([], self.events[:2], self.events[:-1], self.events[::-1]):
            with self.assertRaises(ValueError):
                audit(bad, 10, self.row)
        self.events[1][2] = 10000000000
        with self.assertRaises(ValueError):
            audit(self.events, 10, self.row)
        with self.assertRaises(ValueError):
            overlay(b"wrong revision")


if __name__ == "__main__":
    unittest.main()
