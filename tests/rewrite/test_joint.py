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
