from pathlib import Path
import unittest

from bench_ws_duplex import FACTORS
from check_ws_phases import diagnostic_order, order, read, timings


class PhasesTest(unittest.TestCase):
    def test_order_balances_previous_treatment(self):
        script = Path(__file__).with_name("bench_ws_duplex_guest.sh").read_text()
        neighbors = set()
        for i in range(4):
            seq = order(i)
            self.assertIn(f'phases-{i}) order="{" ".join(seq)}"', script)
            self.assertCountEqual(seq, FACTORS)
            self.assertCountEqual([order(n)[i] for n in range(4)], FACTORS)
            neighbors.update(zip(seq, seq[1:]))
        self.assertEqual(len(neighbors), 12)

    def test_diagnostic(self):
        self.assertEqual(diagnostic_order(0), diagnostic_order(2))
        self.assertEqual(diagnostic_order(0), diagnostic_order(3)[::-1])
        with self.assertRaises(ValueError):
            read("mtu 1500\nFINISHED", 0, True)

    def test_components(self):
        windows = [{"n": 0, "short": [[3, 190]] * 10}]
        timings(windows, [[5, 170]] * 10)
        self.assertEqual(windows[0]["parts"][0], (2, 165, 20, 190))

    def test_invalid_or_missing(self):
        for stamps in ([[3, 2]], [[9, 8]], [[2, 100]], [[5, 190]], [[4, float("nan")]]):
            with self.assertRaises(ValueError):
                timings([{"n": 0, "short": [[3, 190]] * 10}], stamps * 10)
        with self.assertRaises(ValueError):
            timings([{"n": 0, "short": [[3, 190]] * 10}], [])

    def test_short_guest(self):
        with self.assertRaises(ValueError):
            read("mtu 1500\nFINISHED", 0)


if __name__ == "__main__":
    unittest.main()
