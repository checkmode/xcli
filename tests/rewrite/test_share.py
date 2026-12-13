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

    def test_stagger_applies_to_second_download_only(self):
        from check_share import BALANCE_ORDER
        rows = [fixture(c) for c in BALANCE_ORDER]
        with self.assertRaises(ValueError):
            compare(rows, "balance-late", "a"*64)
        for data in rows:
            stream = data["peers"][1]["events"][0]["streams"][0]
            stream[:] = [t+2*10**9 for t in stream]
        x = compare(rows, "balance-late", "a"*64)
        self.assertEqual([a["control"] for a in x["arms"]], ["rapid", "balance"])
        self.assertEqual(x["arms"][0]["d"]["tail_chunks"], 50)
        self.assertEqual(x["arms"][0]["d"]["sum_elapsed_ms"], 22000)
        self.assertEqual(x["arms"][0]["d"]["finish_gap_ms"], 2000)
        self.assertEqual(len(x["runs"][0]["d"]["chunks"]), 7)
        self.assertEqual(len(x["runs"][0]["u"]["chunks"]), 9)
        for mode in ("balance", "share", "balance-step", "balance-fixed"):
            with self.assertRaises(ValueError):
                compare(rows, mode, "a"*64)
        rows[-1]["peers"][1]["events"][1]["streams"][0][0] += 2*10**9
        with self.assertRaises(ValueError):
            compare(rows, "balance-late", "a"*64)

    def test_alternation_and_profiles(self):
        from check_share import BALANCE_ORDER
        rows = [fixture(c) for c in BALANCE_ORDER]
        for data in rows:
            if data["peers"][0]["control"] == "rapid":
                for peer in data["peers"]:
                    for sample in peer["fresh"]:
                        sample[1] += 250_000_000
        x = compare(rows, "balance", "a"*64)
        self.assertEqual([p["p95_reduction"] for p in x["gain_pct"]], [50]*3)
        for mode in ("share", "balance-weak", "balance-fixed", "balance-step"):
            with self.assertRaises(ValueError):
                compare(rows, mode, "a"*64)

    def test_catchup_tracks_cost_per_user(self):
        from check_share import CATCHUP_ORDER
        rows = [fixture(c) for c in CATCHUP_ORDER]
        for data in rows:
            if data["peers"][0]["control"] == "catchup":
                data["peers"][0]["events"][0]["streams"][0][-1] += 300_000_000
                data["peers"][1]["events"][0]["streams"][0][-1] -= 200_000_000
        report = compare(rows, "catchup", "a"*64)
        self.assertEqual(report["arms"][1]["d"]["peer_finish_ms"], [11300, 10800])
        self.assertEqual([p["sum_elapsed_change_ms"] for p in report["gain_pct"]], [100]*3)
        self.assertEqual([p["peer_finish_change_ms"] for p in report["gain_pct"]], [[300, -200]]*3)
        with self.assertRaises(ValueError):
            compare(rows, "balance", "a"*64)

    def test_duet_is_a_shared_rapid_control(self):
        from check_share import DUET_ORDER
        rows = [fixture(c) for c in DUET_ORDER]
        x = compare(rows, "duet", "a"*64)
        self.assertEqual(x["runs"][0]["recovery"], [])
        for profile in ("duet-step", "balance", "share"):
            with self.assertRaises(ValueError):
                compare(rows, profile, "a"*64)
        for r in rows:
            r["changes"] = sample("rapid")["changes"]
        xs = compare(rows, "duet-step", "a"*64)
        self.assertEqual(xs["runs"][0]["recovery"][0]["chunks32_ms"], 639)

    def test_light_peer_separates_idle_and_busy_samples(self):
        from check_share import SLOPE_ORDER
        rows = [fixture(c) for c in SLOPE_ORDER]
        for data in rows:
            bulk, peer = data["peers"]
            peer.update(width=0, bytes_per_stream=0, accepts=145, upload_fresh=[p[:] for p in peer["fresh"]])
            for event in peer["events"]:
                event["streams"] = []
            # Half the probes start after the upload.
            stream = bulk["events"][1]["streams"][0]
            stream[:] = [0, 1]+[i*17_500_000 for i in range(1,257)]+[4_500_000_000]
        result = compare(rows, "light", "a"*64)
        for arm in result["arms"]:
            self.assertEqual(arm["u"]["idle"]["n"], 108)
            self.assertEqual(arm["u"]["active"]["n"], 108)
            self.assertEqual(arm["d"]["active"]["n"], 216)
            self.assertEqual(arm["d"]["heartbeat"]["n"], 240)
        for bad in ("slope", "light-weak", "light-step"):
            with self.assertRaises(ValueError):
                compare(rows, bad, "a"*64)
        peer = rows[0]["peers"][1]
        for key, value in (("actor", 0), ("control", "slope"), ("upload_fresh", []),
                           ("width", 1), ("accepts", 75), ("throttles", 1)):
            old = peer[key]
            peer[key] = value
            with self.assertRaises(ValueError):
                compare(rows, "light", "a"*64)
            peer[key] = old
        peer["events"][0]["beats"].pop()
        with self.assertRaises(ValueError):
            compare(rows, "light", "a"*64)

    def test_slope_comparison_needs_two_bulk_peers(self):
        from check_share import SLOPE_ORDER
        rows = [fixture(c) for c in SLOPE_ORDER]
        self.assertEqual(compare(rows, "slope", "a"*64)["arms"][0]["control"], "bounded")
        step = [dict(r, changes=sample("rapid")["changes"]) for r in rows]
        cuts = compare(step, "slope-step", "a"*64)["before_drop"]
        self.assertEqual([x["seq"] for x in cuts[0]["25"][1]], [47, 48])
        self.assertTrue(cuts[0]["35"][0][1]["crossed"])
        for bad in ("light", "slope-step", "duet"):
            with self.assertRaises(ValueError):
                compare(rows, bad, "a"*64)
