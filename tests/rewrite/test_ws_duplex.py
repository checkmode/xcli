from pathlib import Path
import unittest

from bench_ws_duplex import Duplex
from check_ws_duplex import links, ORDERS, read


def settings():
    result = {}
    for lane in "23":
        result[lane+"0:"] = dict(kind="netem", parent="1:"+lane, options={
            "delay": {"delay": .02}, "loss-random": {"loss": .0025}})
        result[lane+"1:"] = dict(kind="tbf", parent=lane+"0:1", options={"rate": 12500000, "burst": 98300})
        result[lane+"2:"] = dict(kind="pfifo", parent=lane+"1:1", options={"limit": 1000})
    return result


class DuplexChecks(unittest.TestCase):
    def test_expected_order_and_load(self):
        script = Path(__file__).with_name("bench_ws_duplex_guest.sh").read_text()
        for i, order in enumerate(ORDERS):
            self.assertIn(f'{i}) order="{" ".join(order)}"', script)
            self.assertCountEqual(order, ORDERS[0])
            self.assertCountEqual([row[i] for row in ORDERS], ORDERS[0])
            batch = Duplex(i)
            self.assertEqual(batch.count, 177)
            self.assertEqual(batch.seconds, 128)
            self.assertEqual(len(batch.modes), 16)

    def test_wrong_direction(self):
        q = settings()
        links(q, "fifo")
        q["32:"] = dict(kind="fq_codel", parent="31:1", options=dict(
            flows=1024, limit=1000, quantum=1514, target=4999, interval=99999))
        links(q, "down")
        with self.assertRaises(ValueError):
            links(q, "both")
        with self.assertRaises(ValueError):
            links(q, "fifo")

    def test_limiter(self):
        q = settings()
        q["21:"]["options"]["rate"] *= 2
        with self.assertRaises(ValueError):
            links(q, "fifo")

    def test_shared_cannot_pass_duplex(self):
        with self.assertRaises(ValueError):
            links({"20:": settings()["20:"]}, "separate")

    def test_missing_arm(self):
        with self.assertRaises(ValueError):
            read("mtu 1500\nFINISHED\n", 0)


if __name__ == "__main__":
    unittest.main()
