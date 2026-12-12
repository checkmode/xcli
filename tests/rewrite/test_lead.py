import unittest

from benchmark_forward import ingress_route
from check_first_wave import compare as compare_wave
from check_lead import ORDER, READY, compare, fault
from test_first_wave import fixture


class Lead(unittest.TestCase):
    def setUp(self):
        self.rows = []
        for lead in ORDER:
            row = fixture("socks")
            probe = [] if lead == "none" else [
                READY-int(lead)*10**6+d for d in (100, 100_000_000, 120_000_000)]
            row.update(lead=lead, probe_ns=probe, ready_ns=READY,
                       exit_accept_ns=[READY+i//4*10**9+2_500_000+i for i in range(20)])
            self.rows.append(row)

    def test_charge_entire_preparation_interval(self):
        results = compare(self.rows, "socks")["results"]
        for result in results.values():
            self.assertEqual(result["first"]["from_signal"]["p95"], 126)
            self.assertEqual(result["first"]["ttfb"]["p95"], 5)

    def test_no_unaccounted_exit(self):
        accepts = self.rows[0]["exit_accept_ns"]
        for values in (accepts[1:], [0]+accepts, [READY-1]+accepts[1:]):
            self.rows[0]["exit_accept_ns"] = values
            with self.assertRaises(ValueError):
                compare(self.rows, "socks")

    def test_reject_mislabeled_arm_and_failed_probe(self):
        with self.assertRaises(ValueError):
            compare(self.rows[::-1], "socks")
        with self.assertRaises(ValueError):
            compare_wave(self.rows[:6], "wave")
        self.rows[2]["probe_ns"] = []
        with self.assertRaises(ValueError):
            compare(self.rows, "socks")

    def test_fault_compares_close_with_last_first_byte(self):
        rows = [dict(self.rows[0], exit=p, lead="fault", outcome="timeout", finished_ns=950_000_000,
                     probe_ns=[100, 10**8, 7*10**8])
                for p in ("socks", "http", "http", "socks", "socks", "http")]
        self.assertTrue(all(r["first_before_close"] for r in fault(rows)))
        rows[0]["probe_ns"][-1] -= 1
        with self.assertRaises(ValueError):
            fault(rows)

    def test_route_scope(self):
        client = dict(inbounds=[dict(settings=dict(address="192.0.2.1"))])
        fixed = dict(user=["fixture"], inboundTag=["fixed-in"], network="tcp", outboundTag="fixed-out")
        server = dict(routing=dict(rules=[fixed]), outbounds=[dict(tag="reject")])
        ingress_route(client, server)
        local, original = server["routing"]["rules"]
        self.assertEqual(local["ip"], ["127.0.0.1/32"])
        self.assertEqual(local["port"], "19446")
        self.assertEqual(original["ip"], ["192.0.2.1/32"])
        self.assertEqual(original["outboundTag"], "fixed-out")
        self.assertEqual(server["outbounds"][0]["tag"], "reject")
        for rule in (local, original):
            self.assertEqual(rule["user"], ["fixture"])
            self.assertEqual(rule["inboundTag"], ["fixed-in"])
            self.assertEqual(rule["network"], "tcp")
