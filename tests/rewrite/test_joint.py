import unittest

from check_joint import compare, trial, READY
from test_first_wave import fixture

DIGEST = "a"*64


def prepared():
    row = fixture("socks")
    row.update(joint="periodic", lead="120", ready_ns=READY, probe_ns=[100, 200, 300],
               drained=row["resources"][-1], exit_accept_ns=[
                   READY+i//4*10**9+2_500_000+i for i in range(20)],
               outbound=dict(digest=DIGEST, group="observed", meter="mapped",
                             layer="hysteria", brutal_mbps=60, direct=False, soak=0,
                             reserve="warm", exit_rtt_ms=40,
                             stats=dict(hit=1, miss=19, stale=1, prepared=2, cut=0, failed=0)))
    # A prepared socket entered the fixture in the first burst and
    # carried a request in the second. One other socket expired.
    row["exit_accept_ns"][4] = READY+90_000_000
    row["samples"][4]["offsets_ns"][3] = 100_000_000
    row["exit_accept_ns"].append(READY+4_100_000_000)
    return row


class Joint(unittest.TestCase):
    def test_drain_and_early_handler(self):
        result = trial(prepared(), "periodic", "observed", DIGEST)
        self.assertEqual(result["hits"], 1)
        self.assertEqual(result["dials"], 21)
        self.assertEqual(result["signal"]["p95"], 126)
        self.assertEqual(result["repeat"]["p95"], 5)

    def test_recovery_rejects_wrong_cadence_and_missing_peer_data(self):
        row = prepared()
        row.update(joint="regular")
        row["outbound"]["group"] = "recovery"
        run = trial(row, "regular", "recovery", DIGEST)
        self.assertEqual(run["bursts"][1]["hits"], 1)
        row["joint"] = "resume"
        with self.assertRaises(ValueError):
            trial(row, "resume", "recovery", DIGEST)
        with self.assertRaises(ValueError):
            compare([row]*5, "peer", DIGEST)
        with self.assertRaises(ValueError):
            compare([row]*11, "repair", DIGEST)

    def test_pending_spacing_control(self):
        row = prepared()
        row.update(joint="regular")
        row["outbound"]["group"] = "join"
        self.assertEqual(trial(row, "regular", "join", DIGEST)["hits"], 1)
        with self.assertRaises(ValueError):
            trial(row, "regular", "recovery", DIGEST)
        for mode, count in (("join-spacing", 18), ("join-peer", 6)):
            with self.assertRaises(ValueError):
                compare([row]*count, mode, DIGEST)
            with self.assertRaises(ValueError):
                compare([row]*(count-1), mode, DIGEST)

    def test_compare_dropped_spares_and_recovered_group(self):
        row = prepared()
        row.update(joint="late", samples=[], exit_accept_ns=[], resources=[row["drained"]]*13)
        row["outbound"].update(group="recovery", reserve="cut")
        row["outbound"]["stats"].update(hit=40, miss=8, prepared=48, cut=4, stale=8)
        for group in range(12):
            due = group*10**9 + (20_000_000 if group >= 10 else 0)
            for _ in range(4):
                points = [due+j*10**6 for j in range(7)]
                if group not in (0, 10):
                    points[3] -= 800_000_000
                row["samples"].append(dict(seq=len(row["samples"])+1, offsets_ns=points))
                row["exit_accept_ns"].append(READY+points[3]-1)
            if group in (9, 11):
                row["exit_accept_ns"].extend([READY+due+300_000_000]*4)
        row["exit_accept_ns"].sort()
        run = trial(row, "late", "recovery", DIGEST)
        self.assertEqual([g["hits"] for g in run["bursts"][-2:]], [0, 4])
        row["outbound"]["stats"]["cut"] = 3
        with self.assertRaises(ValueError):
            trial(row, "late", "recovery", DIGEST)
        row["outbound"]["stats"]["cut"] = 4
        row["samples"][40]["offsets_ns"][0] -= 20_000_000
        with self.assertRaises(ValueError):
            trial(row, "late", "recovery", DIGEST)

    def test_long_needs_all_heartbeats(self):
        row = prepared()
        row.update(joint="long", elapsed_ns=1800*10**9, heartbeat_ms=[80]*1800,
                   resources=[row["drained"]]*361)
        row["outbound"].update(soak=1800)
        row["outbound"]["stats"].update(miss=7199)
        row["exit_accept_ns"].pop()
        for i in range(20, 7200):
            due = i//4*10**9
            row["samples"].append(dict(seq=i+1, offsets_ns=[due+j*10**6 for j in range(7)]))
            row["exit_accept_ns"].append(READY+due+2_500_000+i)
        row["exit_accept_ns"].append(READY+1800*10**9)
        self.assertEqual(len(trial(row, "long", "observed", DIGEST)["windows"]), 6)
        row["heartbeat_ms"].pop()
        with self.assertRaises(ValueError):
            trial(row, "long", "observed", DIGEST)

    def test_reject_early_accept_and_missing_socket(self):
        row = prepared()
        row["exit_accept_ns"].pop()
        with self.assertRaises(ValueError):
            trial(row, "periodic", "observed", DIGEST)
        row = prepared()
        row["exit_accept_ns"][0] = READY-1
        with self.assertRaises(ValueError):
            trial(row, "periodic", "observed", DIGEST)

    def test_reject_mislabeled_control_and_unverified_hits(self):
        row = prepared()
        for mode, arm, digest in (("periodic", "observed", "f"*64), ("periodic", "both", DIGEST),
                                  ("pairs", "observed", DIGEST)):
            with self.assertRaises(ValueError):
                trial(row, mode, arm, digest)
        with self.assertRaises(ValueError):
            compare([row]*26, "feedback", DIGEST)
        row["outbound"]["stats"].update(hit=2, miss=18, prepared=3)
        with self.assertRaises(ValueError):
            trial(row, "periodic", "observed", DIGEST)

    def test_join_during_setup_and_verified_closure(self):
        from demand_schedule import cadence_offsets
        row = prepared()
        row.update(joint="broken", peer_closes_ns=[3_520_000_000])
        row["outbound"]["group"] = "cadence"
        accepts = []
        for i, ms in enumerate(cadence_offsets("broken")):
            delay = 16 if i == 5 else 81
            points = [ms, ms+1, ms+2, ms+2+delay, ms+82+delay, ms+122+delay, ms+162+delay]
            row["samples"][i]["offsets_ns"] = [x*10**6 for x in points]
            accepts.append(READY+(points[3]-1)*10**6)
        row["exit_accept_ns"] = sorted(accepts+[READY+3_400_000_000])
        self.assertEqual(trial(row, "broken", "cadence", DIGEST)["hit_ids"], [6])
        for closures in ([], [3_600_000_000], [3_000_000_000]):
            row["peer_closes_ns"] = closures
            with self.assertRaises(ValueError):
                trial(row, "broken", "cadence", DIGEST)
        row["peer_closes_ns"] = [3_520_000_000]
        row["samples"][5]["offsets_ns"][3] += 25_000_000
        with self.assertRaises(ValueError):
            trial(row, "broken", "cadence", DIGEST)
