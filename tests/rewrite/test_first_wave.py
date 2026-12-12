import json
from pathlib import Path
import tempfile
import unittest

from check_first_wave import ORDER, PROFILES, compare, sweep


def fixture(protocol):
    snapshot = {name: dict(cpu=1, rss_kib=1024, fds=10) for name in ("client", "core")}
    return dict(layer="hysteria", exit=protocol, rate=60, loss="0%", throttles=0,
                access_rtt_ms=40, exit_rtt_ms=40, resources=[snapshot]*6,
                samples=[dict(seq=i+1, offsets_ns=[i//4*10**9+j*10**6 for j in range(7)])
                         for i in range(20)])


class FirstWave(unittest.TestCase):
    def setUp(self):
        self.rows = [fixture(p) for p in ORDER]

    def test_excludes_dispatch_and_splits_first_four(self):
        self.rows[0]["samples"][3]["offsets_ns"][-1] += 10**6
        result = compare(self.rows, "wave")
        self.assertEqual(result["cold"]["pairs"][0]["socks"], 6)
        self.assertEqual(result["repeat"]["socks"]["ttfb"]["p95"], 5)
        self.assertEqual(result["repeat"]["socks"]["scheduled"]["p95"], 6)

    def test_prediction_does_not_fit_held_out_profile(self):
        with tempfile.TemporaryDirectory() as root:
            for name, (a, b) in PROFILES.items():
                for r in self.rows:
                    r.update(access_rtt_ms=a, exit_rtt_ms=b)
                    for sample in r["samples"]:
                        t = sample["offsets_ns"]
                        t[-1] = t[0] + (a+2*b+int(name == "both"))*10**6
                (Path(root)/f"{name}.jsonl").write_text("\n".join(map(json.dumps, self.rows)))
            for estimate in sweep(Path(root))["estimates"]:
                self.assertEqual(estimate["access_rtts"], 1)
                self.assertEqual(estimate["exit_rtts"], 2)
                self.assertEqual(estimate["residual_ms"], 1)

    def test_reject_profile_and_order(self):
        for rows, profile in ((self.rows, "access"), (self.rows[:-1], "wave"), (self.rows[::-1], "wave")):
            with self.assertRaises(ValueError):
                compare(rows, profile)

    def test_reject_missing_or_overlapping_events(self):
        sample = self.rows[-1]["samples"][-1]
        for index, value in ((2, 0), (0, 1), (-1, 5*10**9)):
            old = sample["offsets_ns"][index]
            sample["offsets_ns"][index] = value
            with self.assertRaises(ValueError):
                compare(self.rows, "wave")
            sample["offsets_ns"][index] = old
        self.rows[-1]["samples"].pop()
        with self.assertRaises(ValueError):
            compare(self.rows, "wave")
