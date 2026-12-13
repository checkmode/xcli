import unittest

from benchmark_forward import second_client
from check_share import ORDER, compare, distribution, pair
from test_wave import sample


def fixture(control):
    peers = [sample(control), sample(control)]
    for i, r in enumerate(peers):
        r["actor"] = i
        r.pop("changes")
        r["resources"] = [dict(s, peer=dict(s["client"])) for s in r["resources"]]
        for q in r["queues"].values():
            q["bytes"] *= 2
    return dict(peers=peers, changes=[])


class Shared(unittest.TestCase):
    def test_independent_routes(self):
        client = dict(inbounds=[dict(port=1)], outbounds=[
            dict(streamSettings=dict(hysteriaSettings=dict(auth="first")))])
        server = dict(inbounds=[dict(settings=dict(clients=[dict(auth="first")]))],
                      outbounds=[dict(protocol="blackhole"), dict(settings=dict(
                          servers=[dict(users=[dict(user="fixture")])]))],
                      routing=dict(rules=[dict(user=["fixture"], outboundTag="fixed-out")]))
        peer = second_client(server, client, 2)
        self.assertEqual(client["inbounds"][0]["port"], 1)
        self.assertEqual(peer["inbounds"][0]["port"], 2)
        token = server["inbounds"][0]["settings"]["clients"][1]["auth"]
        self.assertNotEqual(token, "first")
        for c, auth in ((client, "first"), (peer, token)):
            self.assertEqual(c["outbounds"][0]["streamSettings"]["hysteriaSettings"]["auth"], auth)
        self.assertEqual(server["outbounds"][0], dict(protocol="blackhole"))
        for rule, out, user in zip(server["routing"]["rules"], server["outbounds"][1:], ("fixture", "second2")):
            self.assertEqual(rule["user"], [user])
            self.assertEqual(out["settings"]["servers"][0]["users"][0]["user"], user)
        self.assertEqual(server["routing"]["rules"][1]["outboundTag"], server["outbounds"][2]["tag"])

    def test_balance(self):
        x = compare([fixture(c) for c in ORDER], "share", "a"*64)
        self.assertEqual(x["arms"][0]["d"]["total_mbps"], 97.613)
        self.assertEqual(x["arms"][0]["d"]["worst_jain"], 1)
        self.assertEqual(x["runs"][0]["peak"], 3)
        streams = [[0, 1, t, 4*10**9, 5*10**9] for t in (10**9, 2*10**9)]
        r = distribution(streams)
        self.assertEqual((r["worst_jain"], r["stalled_seconds"], r["idle_seconds"]), (0.5, 3, 1))

    def test_reject_mismatch(self):
        for field, value in (("actor", 0), ("accepts", 74), ("control", "rapid"),
                             ("digest", "b"*64), ("compensation", False)):
            data = fixture("stock")
            data["peers"][1][field] = value
            with self.assertRaises(ValueError):
                pair(data, "share", "a"*64, "stock")
        data = fixture("stock")
        data["peers"][0]["queues"]["40:"]["bytes"] //= 2
        with self.assertRaises(ValueError):
            pair(data, "share", "a"*64, "stock")
