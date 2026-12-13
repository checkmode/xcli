from pathlib import Path
import unittest
from unittest.mock import patch

from bench_ws_duplex import ALGORITHMS, observed_cc
from check_ws_nginx import nginx
from check_ws_phases import order, verify_cc


class ListenerTests(unittest.TestCase):
    def test_rotation(self):
        script = Path(__file__).with_name("bench_ws_duplex_guest.sh").read_text()
        for i in range(4):
            seq = order(i, ALGORITHMS)
            self.assertIn(f'cc-{i}) order="{" ".join(seq)}"', script)
            self.assertCountEqual(seq, ALGORITHMS)

    def test_client_remains_fixed(self):
        verify_cc({"server_cc": "bbr", "client_cc": "cubic"}, "bbr")
        for record in ({"server_cc": "bbr", "client_cc": "bbr"},
                       {"server_cc": "cubic", "client_cc": "cubic"}, {}):
            with self.assertRaises(ValueError):
                verify_cc(record, "bbr")

    def test_ambiguous_socket_rejected(self):
        with patch("bench_ws_duplex.subprocess.check_output") as output:
            for value in ("", "\tbbr info\n\tcubic info", "\treno info"):
                output.return_value = value
                with self.assertRaises(ValueError):
                    observed_cc("sport")
            output.return_value = "0 0 local remote\n\tbbr info"
            self.assertEqual(observed_cc("sport"), "bbr")

    def test_default_launch_unchanged(self):
        with patch("check_ws_nginx.process") as launch:
            with nginx("root", "conf", None):
                launch.assert_called_once_with("nginx", "-p", "root", "-c", "conf")

    def test_reject_invalid_before_bind(self):
        with self.assertRaises(ValueError):
            with nginx("root", "conf", "unknown"):
                self.fail("must not start")
