import unittest
from unittest.mock import patch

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
        with patch("benchmark_forward.SPLIT_EXIT", True):
            peer = second_client(server, client, 2)
        self.assertEqual(server["outbounds"][2]["settings"]["servers"][0]["port"], 19447)
        self.assertNotIn("port", server["outbounds"][1]["settings"]["servers"][0])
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

    def light_rows(self, order):
        rows = [fixture(c) for c in order]
        for data in rows:
            bulk, peer = data["peers"]
            peer.update(width=0, bytes_per_stream=0, accepts=145, upload_fresh=[p[:] for p in peer["fresh"]])
            for event in peer["events"]:
                event["streams"] = []
            # Half the probes start after the upload.
            stream = bulk["events"][1]["streams"][0]
            stream[:] = [0, 1]+[i*17_500_000 for i in range(1,257)]+[4_500_000_000]
        return rows

    def test_dualrun_continuity(self):
        from check_dualrun import audit
        rows = self.light_rows(["bounded"]*45)
        totals = {}
        for i, row in enumerate(rows):
            counts = [74+int(i == 0), 144+int(i == 0)]
            changes = sample("rapid")["changes"]
            if i % 2:
                for c in changes[2:]:
                    c[1] += 31_000_000
                    c[2] += 31_000_000
            for peer, n in zip(row["peers"], counts):
                peer["accepts"] = n
            stats = dict(hit=sum(counts)-6, miss=6, prepared=sum(counts)-2, stale=4, failed=0, cut=0)
            totals = {k: totals.get(k, 0)+v for k,v in stats.items()}
            row.update(margin="elastic", timing="far" if i % 2 else "normal", unused=[2, 2],
                       listeners=[n+2 for n in counts], changes=changes, window=i,
                       continuity=[i, 45+i], cumulative=totals, offset_ns=i*40*10**9,
                       lease_trial=True, cross_window=True)
            row["outbound"] = dict(digest="a"*64, layer="hysteria", direct=False, soak=0,
                brutal_mbps=60, exit_rtt_ms=40, group="recovery", reserve="warm", meter="mapped", stats=stats)
        r = audit(rows, "elastic", "a"*64)
        self.assertTrue(r["complete"])
        self.assertEqual(r["elapsed_s"], 1800)
        self.assertEqual(r["summary"]["latency"]["peer1"]["n"], 3240)
        self.assertEqual(r["phases"]["far"]["windows"], 22)
        self.assertEqual(r["stats"]["hit"]+r["stats"]["miss"], 9812)
        self.assertFalse(audit(rows[:2], "elastic", "a"*64, True)["complete"])
        with self.assertRaises(ValueError):
            audit(rows[:-1], "elastic", "a"*64)
        for obj, key, bad in ((rows[1], "continuity", [0,45]), (rows[1]["peers"][1], "accepts", 145),
                              (rows[1], "timing", "normal"), (rows[2]["cumulative"], "hit", 1),
                              (rows[1], "offset_ns", 42*10**9), (rows[1], "margin", "base"),
                              (rows[1], "window", 2), (rows[1]["peers"][0]["events"][0], "beats", [])):
            old = obj[key]
            obj[key] = bad
            with self.assertRaises(ValueError):
                audit(rows, "elastic", "a"*64)
            obj[key] = old

        for row in rows[:2]:
            row["margin"] = "lease"
            row["outbound"]["group"] = "cadence"
        result = audit(rows[:2], "cadence", "a"*64, True)
        self.assertEqual(result["repeated"]["windows"], 1)
        self.assertEqual(result["repeated"]["starts"]["peer1"]["second"]["p50"], 250)
        for policy in ("lease", "join", "elastic"):
            with self.assertRaises(ValueError):
                audit(rows[:2], policy, "a"*64, True)

        from check_glidesoak import compare as endurance
        from copy import deepcopy
        base, glide = deepcopy(rows), deepcopy(rows)
        for arm, group in enumerate((base, glide)):
            for i, row in enumerate(group):
                row.update(margin="lease", first_us=30000, stream_kib=8192,
                           rx_mode="glide" if arm else "base",
                           credit=[8192<<10, 50000, 0, 100000, 0, 0, 0, 0, 0,
                                   (704 if arm else 8192)<<10, 31, 0, 0])
                row["outbound"]["group"] = "cadence"
                for actor, peer in enumerate(row["peers"]):
                    for j, key in enumerate(("fresh", "upload_fresh")):
                        if peer.get(key):
                            start = 30_000_000+arm*1000+4*i+2*actor+j
                            peer[key][0] = [start, start+250_000_000]
                stream = row["peers"][0]["events"][1]["streams"][0]
                stream[:] = [0, 1]+[j*22_000_000 for j in range(1,257)]+[5_700_000_000]
        r = endurance(base, glide, "clean", "a"*64)
        self.assertTrue(r["complete"])
        self.assertEqual(r["paired"]["first40"]["candidate"]["n"], 1800)
        self.assertEqual(len(r["blocks"]), 3)
        self.assertFalse(endurance(base[:1], glide[:1], "clean", "a"*64, partial=True)["complete"])
        for bad in (glide[:-1], glide[::-1], base):
            with self.assertRaises(ValueError):
                endurance(base, bad, "clean", "a"*64)
        with self.assertRaises(ValueError):
            endurance(base[:-1], glide[:-1], "clean", "a"*64)
        with self.assertRaises(ValueError):
            endurance(base, glide, "weak", "a"*64)
        from check_forecastsoak import compare as idle
        cadence, forecast_rows = deepcopy(base), deepcopy(glide)
        for name, group in (("cadence", cadence), ("forecast", forecast_rows)):
            extra = 0
            for i, row in enumerate(group):
                for key in ("stream_kib", "rx_mode", "credit"):
                    del row[key]
                row["outbound"]["group"] = name
                delay = (100, 300, 480)[i % 3] if 15 <= i < 30 else 0
                extra += delay*10**6
                row.update(raw_prepared=row["cumulative"]["prepared"], carried=[0, 0],
                           raw_listeners=row["listeners"][:], idle_ms=delay, idle_ns=delay*10**6,
                           heads=[[phase*20*10**9+j*10**6 for j in (80, 81, 120, 160, 200)] for phase in range(2)])
                row["offset_ns"] += extra
            group[-1]["drained"] = group[-1]["peers"][0]["resources"][-1]
        forecast_rows[35]["carried"][1] = 1
        forecast_rows[35]["raw_listeners"][1] += 1
        forecast_rows[35]["raw_prepared"] += 1
        forecast_rows[36]["raw_listeners"][1] -= 1
        forecast_rows[36]["heads"][0][:2] = [-500000000, -499000000]
        r = idle(cadence, forecast_rows, "clean", "a"*64)
        self.assertTrue(r["complete"])
        self.assertEqual(r["runs"]["forecast"]["blocks"][2]["download"]["prepared"], 1)
        self.assertEqual(r["blocks"][1]["first40"]["reference"]["n"], 600)
        self.assertFalse(idle(cadence[:2], forecast_rows[:2], "clean", "a"*64, partial=True)["complete"])
        for i, field, bad in ((17, "idle_ms", 0), (22, "idle_ns", 0), (35, "raw_prepared", 0),
                              (36, "carried", [0, 1]), (44, "drained", {}), (44, "carried", [0, 1])):
            saved = forecast_rows[i][field]
            forecast_rows[i][field] = bad
            with self.assertRaises(ValueError):
                idle(cadence, forecast_rows, "clean", "a"*64)
            forecast_rows[i][field] = saved

        for name, group in (("forecast", cadence), ("center", forecast_rows)):
            for row in group:
                row["outbound"]["group"] = name
                for peer in row["peers"]:
                    peer["loss"] = "0.25%"
        r = idle(cadence, forecast_rows, "weak", "a"*64, center=True)
        self.assertEqual(r["runs"]["center"]["blocks"][2]["download"]["prepared"], 1)
        with self.assertRaises(ValueError):
            idle(cadence, forecast_rows, "weak", "a"*64)
        with self.assertRaises(ValueError):
            idle(cadence, forecast_rows, "clean", "a"*64, center=True)

        glide[0]["peers"][1]["fresh"] = base[0]["peers"][1]["fresh"]
        with self.assertRaises(ValueError):
            endurance(base, glide, "clean", "a"*64)

        from check_recur import compare as recur, ORDER as arms, OFFSETS
        series = []
        for i, arm in enumerate(arms):
            for j, row in enumerate(deepcopy(rows[:4])):
                row.update(margin="lease", first_us=OFFSETS[i//2], continuity=[j, 4+j])
                row["outbound"]["group"] = arm
                for actor, peer in enumerate(row["peers"]):
                    for key in ("fresh", "upload_fresh"):
                        if peer.get(key):
                            start = row["first_us"]*1000 + 2*len(series)+actor
                            peer[key][0] = [start, start+250_000_000]
                series.append(row)
        r = recur(series, "clean", "a"*64)
        self.assertTrue(r["complete"])
        self.assertEqual(len(r["pairs"]), 3)
        self.assertEqual(r["pairs"][0]["extra_dials"], 0)
        self.assertFalse(recur(series[:5], "clean", "a"*64, True)["complete"])
        for bad in (series[:-1], series[4:8]+series[:4]+series[8:], series[:16]+series[:8]):
            with self.assertRaises(ValueError):
                recur(bad, "clean", "a"*64)
        with self.assertRaises(ValueError):
            recur(series, "weak", "a"*64)
        follow = deepcopy(series)
        for i, row in enumerate(follow):
            row["outbound"]["group"] = "follow" if arms[i//4] == "cadence" else "cadence"
            row["first_us"] = 30000
            for actor, peer in enumerate(row["peers"]):
                for key in ("fresh", "upload_fresh"):
                    if peer.get(key):
                        peer[key][0] = [30_000_000+2*i+actor, 280_000_000+2*i+actor]
        self.assertTrue(recur(follow, "clean", "a"*64, follow=True)["complete"])
        with self.assertRaises(ValueError):
            recur(follow, "clean", "a"*64)
        with self.assertRaises(ValueError):
            recur(series, "clean", "a"*64, follow=True)
        series[0]["peers"][1]["upload_fresh"][0][0] += 6_000_000
        with self.assertRaises(ValueError):
            recur(series, "clean", "a"*64)

        from check_creditpair import compare as credit, order
        sizes = order(704)
        for i, row in enumerate(follow):
            row["stream_kib"] = sizes[i//4]
            row["outbound"]["group"] = "cadence"
            peer = row["peers"][1]
            peer["upload_fresh"][0][1] += 100
            stream = row["peers"][0]["events"][1]["streams"][0]
            stream[:] = [0, 1]+[j*22_000_000 for j in range(1,257)]+[5_700_000_000]
        from check_forecast import compare as forecast, ORDER as policies
        prediction = deepcopy(follow)
        for i, row in enumerate(prediction):
            del row["stream_kib"]
            row["outbound"]["group"] = policies[i//4]
            row.update(raw_prepared=row["cumulative"]["prepared"], carried=[0,0],
                       raw_listeners=row["listeners"][:],
                       heads=[[phase*20*10**9+j*10**6 for j in (80,81,120,160,200)] for phase in range(2)])
        prediction[5]["carried"][1] = 1
        prediction[5]["raw_listeners"][1] += 1
        prediction[5]["raw_prepared"] += 1
        prediction[6]["raw_listeners"][1] -= 1
        prediction[6]["heads"][0][:2] = [-500000000,-499000000]
        r = forecast(prediction, "clean", "a"*64)
        self.assertTrue(r["complete"])
        self.assertEqual(r["pairs"][0]["extra_dials"], 0)
        self.assertTrue(r["runs"][1]["heads"][4]["prepared"])
        self.assertFalse(forecast(prediction[:6], "clean", "a"*64, True)["complete"])
        for i, field, invalid in ((5,"raw_prepared",0), (5,"raw_listeners",[1,1]), (7,"carried",[0,1]),
                                 (6,"heads",[]), (0,"heads",[[10,1,0,0,0]]*2)):
            old = prediction[i][field]
            prediction[i][field] = invalid
            with self.assertRaises(ValueError):
                forecast(prediction, "clean", "a"*64)
            prediction[i][field] = old
        shifted = deepcopy(prediction)
        for i, row in enumerate(shifted):
            row["outbound"]["group"] = "center" if policies[i//4] == "forecast" else "forecast"
            if not i % 4:
                extra = 0
            delay = (100, 300, 480)[(i//8+i%4-1) % 3] if i % 4 else 0
            extra += delay*10**6
            row.update(idle_ms=delay, idle_ns=delay*10**6)
            row["offset_ns"] += extra
            if i % 4 == 3:
                row["drained"] = row["peers"][0]["resources"][-1]
        result = forecast(shifted, "clean", "a"*64, center=True)
        self.assertTrue(result["complete"])
        self.assertEqual(result["pairs"][1]["extra_dials"], 0)
        self.assertEqual(result["runs"][2]["arm"], "center")
        with self.assertRaises(ValueError):
            forecast(shifted, "clean", "a"*64)
        from check_stage import ORDER as modes, compare as stage
        staged = []
        for i, mode in enumerate(modes):
            for row in deepcopy(shifted[i//3*8:i//3*8+4]):
                row["outbound"]["group"] = "center"
                row.update(rx_mode=mode, stream_kib=8192, stages=[],
                           credit=[8192<<10, 50000, 0, 100000, 0, 0, 0, 0, 0,
                                   (8192 if mode == "base" else 704)<<10, 31, 0, 0])
                for peer in row["peers"]:
                    for key in ("fresh", "upload_fresh"):
                        if peer.get(key):
                            peer[key][0][1] += 10000*i
                for phase, field in enumerate(("fresh", "upload_fresh")):
                    for j, (a, b) in enumerate(row["peers"][1][field]):
                        times = [20*10**9*phase+a+(b-a)*k//6 for k in range(1,6)]
                        row["stages"].append([j, *(times if j else row["heads"][phase])])
                staged.append(row)
        staged[8]["credit"][4:10] = [1, 1, 150000, 500000, 8192<<10, 896<<10]
        result = stage(staged, "clean", "a"*64)
        self.assertTrue(result["complete"])
        self.assertEqual(result["runs"][2]["traces"][0]["final"], 896<<10)
        self.assertFalse(stage(staged[:5], "clean", "a"*64, True)["complete"])
        for obj, key, bad in ((staged[8]["credit"],9,8192<<10), (staged[0]["stages"][1],0,0),
                              (staged[0]["stages"][0],1,42), (staged[1]["stages"][4],5,0),
                              (staged[0],"stages",[]), (staged[0],"rx_mode","step")):
            saved = obj[key]
            obj[key] = bad
            with self.assertRaises(ValueError):
                stage(staged, "clean", "a"*64)
            obj[key] = saved
        shifted[10]["idle_ms"] = 100
        with self.assertRaises(ValueError):
            forecast(shifted, "clean", "a"*64, center=True)
        result = credit(follow, "clean", "a"*64)
        self.assertTrue(result["complete"])
        self.assertEqual(result["pairs"][1]["first40"]["reference"]["n"], 160)
        self.assertEqual(result["pairs"][0]["echo"]["n"], 76)
        self.assertEqual(result["pairs"][2]["rate_change_pct"]["u"], 0)
        with self.assertRaises(ValueError):
            credit(follow[:-1], "clean", "a"*64)
        with self.assertRaises(ValueError):
            credit(follow[:16]+follow[:8], "clean", "a"*64)
        with self.assertRaises(ValueError):
            credit(follow, "clean", "a"*64, candidate=1152)
        for i, row in enumerate(follow):
            row["stream_kib"] = order(1152)[i//4]
        self.assertTrue(credit(follow, "clean", "a"*64, candidate=1152)["complete"])
        follow[0]["stream_kib"] = 704
        with self.assertRaises(ValueError):
            credit(follow, "clean", "a"*64)

        from check_rx import compare as rx, ORDER as rotation
        trial = deepcopy(follow+deepcopy(follow[:12]))
        for i, row in enumerate(trial):
            mode = rotation[i//4]
            kib = 8192 if mode == "base" else 704
            row.update(stream_kib=kib, rx_mode=mode,
                       credit=[kib<<10, 50000, 0, 100000, 0, 0, 0, 0, 0, kib<<10])
            for actor, peer in enumerate(row["peers"]):
                for field in ("fresh", "upload_fresh"):
                    if peer.get(field):
                        peer[field][0][1] = 280_000_000+3*i+actor+int(field == "upload_fresh")
        r = rx(trial, "clean", "a"*64)
        self.assertEqual(len(r["rotations"]), 3)
        short = rx(trial[:12], "clean", "a"*64, verify_build=True)
        self.assertTrue(short["build_verified"])
        self.assertFalse(short["complete"])
        with self.assertRaises(ValueError):
            rx(trial[:12], "clean", "a"*64)
        with self.assertRaises(ValueError):
            rx(trial, "clean", "a"*64, verify_build=True)
        self.assertEqual(r["rotations"][0]["base"]["first40"]["delta_ms"], 0)
        self.assertFalse(rx(trial[:11], "clean", "a"*64, True)["complete"])
        with self.assertRaises(ValueError):
            rx(trial[:-1], "clean", "a"*64)
        with self.assertRaises(ValueError):
            rx(trial[12:24]+trial[:12]+trial[24:], "clean", "a"*64)

        from check_rx import EARLY_ORDER
        for i, row in enumerate(trial):
            mode = EARLY_ORDER[i//4]
            row["rx_mode"] = mode
            row["credit"].extend([400, 175 if mode == "early" else 0, 0])
        early = rx(trial, "clean", "a"*64, early=True)
        self.assertEqual(len(early["rotations"]), 3)
        self.assertEqual(early["rotations"][1]["adaptive"]["rate_change_pct"]["u"], 0)
        self.assertEqual(early["runs"][0]["segments_ms"][0], [176,176,352,704,4224,68])
        with self.assertRaises(ValueError):
            rx(trial, "clean", "a"*64)
        with self.assertRaises(ValueError):
            rx(trial[:12], "clean", "a"*64, early=True, verify_build=True)
        for i, field, bad in ((0,11,1), (8,11,0), (8,11,188), (8,10,70), (8,12,1)):
            credit = trial[i]["credit"]
            saved, credit[field] = credit[field], bad
            with self.assertRaises(ValueError):
                rx(trial, "clean", "a"*64, early=True)
            credit[field] = saved

        for row in trial:
            if row["rx_mode"] == "early":
                row["rx_mode"] = "glide"
                row["stream_kib"] = 8192
                row["credit"][0] = 8192<<10
                row["credit"][11] = 0
        self.assertTrue(rx(trial, "clean", "a"*64, glide=True)["complete"])
        with self.assertRaises(ValueError):
            rx(trial, "clean", "a"*64, glide=True, early=True)
        row = trial[8]
        row["credit"][4:10] = [1, 1, 150000, 500000, 600000, 8192<<10]
        with self.assertRaises(ValueError):
            rx(trial, "clean", "a"*64, glide=True)
        row["credit"][8] = 8192<<10
        self.assertTrue(rx(trial, "clean", "a"*64, glide=True)["complete"])

        for cell in trial:
            if cell["rx_mode"] == "glide":
                cell["rx_mode"] = "restore"
            elif cell["rx_mode"] == "adaptive":
                cell["rx_mode"] = "glide"
                cell["stream_kib"] = 8192
                cell["credit"][0] = 8192<<10
        with self.assertRaises(ValueError):
            rx(trial, "clean", "a"*64, restore=True)
        row["credit"][8] = row["credit"][7]
        self.assertTrue(rx(trial, "clean", "a"*64, restore=True)["complete"])
        with self.assertRaises(ValueError):
            rx(trial, "clean", "a"*64, restore=True, glide=True)

    def test_credit_promotion_requires_deep_offset(self):
        from check_rx import observation
        row = dict(rx_mode="adaptive", stream_kib=704,
                   credit=[704<<10, 50000, 100, 200, 2, 1, 150000, 500000, 600000, 2048<<10])
        self.assertEqual(observation(row, "adaptive")["deep"], 1)
        for index, bad in ((0, 0), (2, 0), (4, 0), (5, 0), (6, 1024),
                           (7, 0), (8, 499999), (9, 704<<10)):
            copy = row["credit"][:]
            copy[index] = bad
            with self.assertRaises(ValueError):
                observation(dict(row, credit=copy), "adaptive")
        with self.assertRaises(ValueError):
            observation(dict(row, rx_mode="fixed"), "fixed")

    def test_matched_upload_keeps_window_identity(self):
        from check_matched_upload import matched
        a = {(i,j): (100, j < 45+(i%2), False, 80) for i in range(4) for j in range(72)}
        b = {(i,j): (106, j < 46-(i%2), j == 4, 83) for i in range(4) for j in range(72)}
        r = matched(a,b)
        self.assertEqual(r["active"]["reference"]["n"], 182)
        self.assertEqual(r["common"]["candidate"]["n"], 180)
        self.assertEqual(r["gap_counts"]["candidate"], 4)
        self.assertEqual(r["echo"]["difference_ms"], 3)
        self.assertEqual(r["settled"]["n"], 48)
        self.assertEqual(r["first40"]["delta_ms"], 6)
        b[0,39] = (106, False, False, 83)
        with self.assertRaises(ValueError):
            matched(a,b)
        del b[0,39]
        with self.assertRaises(ValueError):
            matched(a,b)

    def test_margin_trace(self):
        rows = self.light_rows(["bounded"]*6)
        for row, arm in zip(rows, "base trim trim base base trim".split()):
            window = 315000 if arm == "trim" else 375000
            row.update(margin=arm, timing="normal", unused=[2, 2], listeners=[77, 147],
                       changes=sample("rapid")["changes"], drift_ns=12,
                       flight=[[i*10**6, i*1000, 200000, window, 7500000, 40000000, 46000000]
                               for i in range(5500,6501,6)],
                       backlog=[[i*10**6, i*10**6+1000000, 80000, 60, 0]
                                for i in (5900,5960,5980,*range(6010,6301,10))])
            row["outbound"] = dict(digest="a"*64, layer="hysteria", direct=False, soak=0,
                brutal_mbps=60, exit_rtt_ms=40, group="recovery", reserve="warm", meter="mapped",
                stats=dict(hit=214, miss=6, prepared=218, stale=4, failed=0, cut=0))
        r = compare(rows, "margin-trace", "a"*64)
        self.assertEqual(r["runs"][1]["evidence"]["window_bytes"], 315000)
        for mode in ("timing-sham", "margin-step", "margin-far", "margin-weak", "margin-steady"):
            with self.assertRaises(ValueError):
                compare(rows, mode, "a"*64)
        for d, k, v in ((rows[1], "margin", "base"), (rows[1]["flight"][5], 3, 375000),
                        (rows[2], "backlog", []), (rows[3], "drift_ns", 5000000)):
            old = d[k]
            d[k] = v
            with self.assertRaises(ValueError):
                compare(rows, "margin-trace", "a"*64)
            d[k] = old

        for row in rows:
            row["lease_trial"] = True
            if row["margin"] == "trim":
                row["margin"] = "lease"
            row["flight"] = []
            for t in (*range(4000, 6500, 6), *range(8000, 10000, 6)):
                boosted = t < 5000
                limit = 393216 if boosted or row["margin"] == "base" else 330301
                row["flight"].append([t*10**6, t*1000, 200000, limit, 7864320, 40000000,
                                      41000000, 9830400 if boosted else 7864320, 200000000])
        r = compare(rows, "lease-trace", "a"*64)
        evidence = r["runs"][1]["evidence"]
        self.assertEqual(evidence["window_bytes"], 330301)
        self.assertGreater(evidence["recovery"][0]["boosted"], 0)
        self.assertEqual(evidence["recovery"][1]["boosted"], 0)
        for i, k, value in ((0, 8, 0), (0, 6, 45000000), (0, 3, 330301), (-1, 3, 393216)):
            point = rows[1]["flight"][i]
            old = point[k]
            point[k] = value
            with self.assertRaises(ValueError):
                compare(rows, "lease-trace", "a"*64)
            point[k] = old

        from copy import deepcopy
        from check_share import CROSS_ORDER
        matrix = []
        for arm in CROSS_ORDER:
            source = rows[0] if arm in ("base", "revoke") else rows[1]
            case = deepcopy(source)
            case.update(margin=arm, cross_window=True)
            delta = {"base": 0, "elastic": 5, "revoke": 10, "lease": 17}[arm]
            for probe in case["peers"][1]["fresh"]:
                probe[1] += delta*10**6
            matrix.append(case)
        r = compare(matrix, "cross-trace", "a"*64)
        self.assertEqual(len(r["blocks"]), 3)
        for effect in r["blocks"]:
            self.assertEqual(effect["peer95"], dict(window=5, revoke=10, both=17, interaction=2,
                                                    window_with_revoke=7, revoke_with_window=12))
        for wrong in (matrix[:-1], matrix[1:]+matrix[:1]):
            with self.assertRaises(ValueError):
                compare(wrong, "cross-trace", "a"*64)
        matrix[1]["flight"][0][6] = 45000000
        compare(matrix, "cross-trace", "a"*64)
        matrix[3]["flight"][0][6] = 45000000
        with self.assertRaises(ValueError):
            compare(matrix, "cross-trace", "a"*64)

    def test_upload_gap_boundaries(self):
        from check_share import upload_overlap
        row = self.light_rows(["bounded"])[0]
        bulk, peer = row["peers"]
        chunks = [i*10_000_000 for i in range(1, 65)]
        chunks[25:] = [v+190_000_000 for v in chunks[25:]]
        bulk["events"][1]["streams"][0][2:66] = chunks
        peer["upload_fresh"] = [[a, a+11_000_000] for a in
                                (249_999_999, 250_000_000, 449_999_999, 450_000_000, chunks[-1])]
        self.assertEqual(upload_overlap(row)["fresh"], dict(inside=[11, 11], outside=[11]))

    def test_matching_upload_opens(self):
        from check_share import matched_opens
        rows = self.light_rows(["bounded"]*4)
        for i, row in enumerate(rows):
            row["margin"] = "base" if i < 3 else "elastic"
            bulk, peer = row["peers"]
            if i in (0, 3):
                s = bulk["events"][1]["streams"][0]
                s[20:] = [t+200_000_000 for t in s[20:]]
            peer["upload_fresh"] = [[400_000_000, 500_000_000+i*10_000_000]]
        self.assertEqual(matched_opens(rows), dict(eligible_cells=2, matched=[
            dict(arm="base", index=0, inside=1, outside=2, delta_ms=-15)]))

    def test_shifted_capacity(self):
        from check_share import TIMING_PAIRS, SCHEDULES
        for mode, (a, b) in TIMING_PAIRS.items():
            rows = self.light_rows(["bounded"]*6)
            for row, arm in zip(rows, (a, b, b, a, a, b)):
                start, rate = SCHEDULES[arm]
                row.update(timing=arm, unused=[2, 2], listeners=[77, 147],
                           changes=sample("rapid")["changes"])
                for i, t in enumerate((start, start+2), 2):
                    n = round(t*10**9)
                    row["changes"][i] = [rate if i == 2 else 100, n, n+10**6]
                row["outbound"] = dict(digest="a"*64, layer="hysteria", direct=False, soak=0,
                    brutal_mbps=60, exit_rtt_ms=40, group="recovery", reserve="warm", meter="mapped",
                    stats=dict(hit=214, miss=6, prepared=218, stale=4, failed=0, cut=0))
            result = compare(rows, mode, "a"*64)
            echoes = [r["transition"]["peers"][1]["echo_index"] for r in result["runs"]]
            self.assertEqual(echoes, [23,25,25,23,23,25] if mode == "timing-shift" else [24]*6)
            indices = [r["transition"]["peers"][1]["index"] for r in result["runs"]]
            self.assertEqual(indices, [45,49,49,45,45,49] if mode == "timing-shift" else [47]*6)
            with self.assertRaises(ValueError):
                compare(rows, "guard-clean", "a"*64)
            rows[1]["timing"] = a
            with self.assertRaises(ValueError):
                compare(rows, mode, "a"*64)
            rows[1]["timing"] = b
            rows[1]["changes"][2][2] += 11_000_000
            with self.assertRaises(ValueError):
                compare(rows, mode, "a"*64)
            rows[1]["changes"][2][2] -= 11_000_000
            rows[1]["changes"][2][0] = 35
            with self.assertRaises(ValueError):
                compare(rows, mode, "a"*64)

    def test_guard_fault_budget(self):
        for mode in ("guard-down", "guard-cut", "guard-clean"):
            rows = self.light_rows(["bounded"]*6)
            for row, group in zip(rows, "recovery guard guard recovery recovery guard".split()):
                row["changes"] = sample("rapid")["changes"]
                down = mode == "guard-down"
                unused = [6, 12] if down else [8, 12]
                row.update(unused=unused, listeners=[75+unused[0], 145+unused[1]])
                stats = dict(hit=0 if down else 200, miss=220 if down else 20,
                             prepared=18 if down else 220, stale=sum(unused), failed=0,
                             cut=18 if down else 20 if mode == "guard-cut" else 0)
                row["outbound"] = dict(digest="a"*64, layer="hysteria", direct=False, soak=0,
                    brutal_mbps=60, exit_rtt_ms=40, group=group, all_cut=down,
                    reserve="warm" if mode == "guard-clean" else "cut", stats=stats, meter="mapped")
            result = compare(rows, mode, "a"*64)
            self.assertEqual([a["arm"] for a in result["arms"]], ["recovery", "guard"])
            rows[1]["outbound"]["group"] = "recovery"
            with self.assertRaises(ValueError):
                compare(rows, mode, "a"*64)
            rows[1]["outbound"]["group"] = "guard"
            if down:
                rows[1]["unused"][0] += 15
                rows[1]["listeners"][0] += 15
                rows[1]["outbound"]["stats"].update(prepared=33, stale=33, cut=33)
                with self.assertRaises(ValueError):
                    compare(rows, mode, "a"*64)
            else:
                with self.assertRaises(ValueError):
                    compare(rows, "guard-down", "a"*64)

    def test_split_accounting(self):
        for mode in ("split-step", "split-cut", "split-bulk", "split-weak", "split-steady"):
            bulk = mode == "split-bulk"
            a, b = ("warm", "cut") if mode == "split-cut" else ("stock", "warm")
            rows = [fixture("bounded") for _ in range(6)] if bulk else self.light_rows(["bounded"]*6)
            for data, arm in zip(rows, (a, b, b, a, a, b)):
                if mode != "split-steady":
                    data["changes"] = sample("rapid")["changes"]
                if mode == "split-weak":
                    for r in data["peers"]:
                        r["loss"] = "0.25%"
                data.update(unused=[0, 0], listeners=[75, 75 if bulk else 145])
                out = data["outbound"] = dict(digest="a"*64, layer="hysteria", direct=False, soak=0,
                    brutal_mbps=60, exit_rtt_ms=40, reserve=arm, stats={}, meter="stock")
                if arm != "stock":
                    n = sum(data["listeners"])
                    out.update(group="recovery", meter="mapped",
                               stats=dict(hit=n-20, miss=20, prepared=n, stale=20, failed=0,
                                          cut=20 if arm == "cut" else 0))
                    data["unused"] = [8, 12]
                    data["listeners"] = [x+y for x, y in zip(data["listeners"], data["unused"])]
            result = compare(rows, mode, "a"*64)
            self.assertEqual(result["arms"][1]["ms"]["peer1"]["n"], 216)
            if not bulk:
                self.assertEqual(result["arms"][1]["ms"]["upload_active"]["n"], 108)
            for obj, key in ((rows[1]["listeners"], 0), (rows[1]["unused"], 1),
                             (rows[1]["peers"][1], "actor"), (rows[1]["outbound"]["stats"], "hit"),
                             (rows[1]["outbound"]["stats"], "cut")):
                obj[key] += 1
                with self.assertRaises(ValueError):
                    compare(rows, mode, "a"*64)
                obj[key] -= 1
            with self.assertRaises(ValueError):
                compare(rows, "light-step", "a"*64)

    def test_light_peer_separates_idle_and_busy_samples(self):
        from check_share import SLOPE_ORDER
        rows = self.light_rows(SLOPE_ORDER)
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
