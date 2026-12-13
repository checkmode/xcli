from pathlib import Path
import unittest

from check_ws_fixed import order
from check_ws_reserve import POLICIES, attach, verify
from test_ws_fixed import record


class ReserveTests(unittest.TestCase):
    def test_orders(self):
        script = Path(__file__).with_name("bench_ws_duplex_guest.sh").read_text()
        for i in range(4):
            self.assertIn(f'reserve-{i}) order="{" ".join(order(i, POLICIES))}"', script)

    def test_accounting(self):
        row = dict(record(), syn=0, support=False, tfo=False, expired=2, accepted=179,
                   counts=dict(H=140, M=37, S=2, P=142, F=0, C=0))
        verify(row, "warm-on", False)
        for field, value in (("H", 139), ("M", 0), ("P", 141), ("F", 1), ("C", 1), ("S", 0)):
            with self.assertRaises(ValueError):
                verify(dict(row, counts={**row["counts"], field: value}), "warm-on", False)
        with self.assertRaises(ValueError):
            verify(dict(row, auth=179), "warm-on", False)
        with self.assertRaises(ValueError):
            verify(row, "base-off", False)

    def test_preparation_allows_only_greeting_before_request(self):
        phases = [[2, 350]] * 160
        trace = [[-120, -119, 230, 281, 0, None]] * 160
        windows = [dict(n=i, short=[[1, 400]] * 10) for i in range(16)]
        attach(windows, phases, trace)
        self.assertEqual(windows[0]["lead"][0], 121)
        trace[-1] = [-120, -119, 1, 281, 0, None]
        with self.assertRaises(ValueError):
            attach(windows, phases, trace)
