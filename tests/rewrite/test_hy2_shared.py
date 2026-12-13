from unittest import TestCase
from contextlib import ExitStack
from hy2_fair import combine_listener, Link
from hy2_shared import plan, ARMS, CEILINGS, SCENARIOS
from check_hy2_shared import load


class SharedTests(TestCase):
    def test_pair(self):
        for mode in ("off", "both"):
            srv = {"inbounds": [{"port": port, "settings": {"clients": [{"email": str(port)}]}}
                                for port in (1000, 1001)]}
            self.assertEqual(combine_listener(srv, [1000, 1001], mode), [1000, 1000])
            listener, = srv["inbounds"]
            self.assertEqual(listener["settings"]["clients"], [{"email": "1000"}, {"email": "1001"}])
        with self.assertRaises(ValueError):
            combine_listener({}, [], "0")

    def test_rtt(self):
        with ExitStack() as stack:
            for invalid in [(0, 40), (20,), (20, 40, 80)]:
                with self.assertRaises(ValueError):
                    Link(stack, [1, 1], rtt=invalid)
            with self.assertRaises(ValueError):
                Link(stack, [1, 1], scheduler=object(), rtt=(20, 100))

    def test_order(self):
        for arms in (ARMS, CEILINGS):
            for scenario in SCENARIOS:
                orders = [[a for p, a in plan(i, arms) if p == scenario] for i in range(3)]
                for order in orders:
                    self.assertCountEqual(order, arms)
                for column in zip(*orders):
                    self.assertCountEqual(column, arms)

    def test_missing(self):
        with self.assertRaises(ValueError):
            load("FINISHED", 0)

    def test_single_uses_only_one_active_peer(self):
        from check_hy2_shared import single_metrics
        from test_hy2_fair import fixture
        r = fixture(0, False)
        r.update(cpu=[1, 2], down=[3000, 0], lost=[3, 0], missing=[[]],
                 marks=[r["marks"][0], []], probes=r["probes"][:1])
        self.assertEqual(single_metrics(r)["rate"], 12 * 2**20 / 1e6)
        for key, value in [("down", [3000, 1]), ("marks", [r["marks"][0], [1]]),
                           ("probes", [r["probes"][0][:-1]]), ("cpu", [1, 2, 3])]:
            with self.assertRaises(ValueError):
                single_metrics(dict(r, **{key: value}))
