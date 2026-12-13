import unittest
from unittest.mock import patch

import flow_step
from build_pacing import render
from check_flow import LONG_VOLUME, TICK
from check_pacing import audit, phases
from test_flow import fixture


def row(control):
    data = fixture(1)
    data.update(control=control, digest="a"*64, cap_mbps=100,
                queues={k: dict(bytes=LONG_VOLUME, drops=0, packets=55000) for k in ("20:", "40:")},
                changes=[[rate, s*10**9, s*10**9+10**6] for rate, s in ((35, 2), (100, 6))],
                bytes_per_stream=LONG_VOLUME)
    for event in data["events"]:
        event["streams"] = [[0, 1]+[i*40_000_000 for i in range(1,257)]+[11*10**9]]
    return data


class Pacing(unittest.TestCase):
    def test_ceiling_fixture_dispatch(self):
        env = dict(BENCH_PARENT_NET="parent", BENCH_CONTROL="ceiling", BENCH_FLOW_CAP="100",
                   BENCH_ACCESS_DELAY="20", BENCH_LOSS="0%", BENCH_CORE_BUILD="1")
        with patch.dict(flow_step.os.environ, env, clear=True), \
             patch.object(flow_step.os, "readlink", return_value="child"), \
             patch.object(flow_step.os, "listdir", return_value=["lo"]) as links, \
             patch.object(flow_step.subprocess, "Popen", side_effect=InterruptedError) as start:
            with self.assertRaises(InterruptedError):
                flow_step.main()
            start.assert_called_once()
            links.return_value = ["lo", "eth0"]
            with self.assertRaises(RuntimeError):
                flow_step.main()
            start.assert_called_once()

    def test_dispatch_backlog_stays_in_scheduled_window(self):
        data = row("stock")
        beats = data["events"][0]["beats"]
        beats[9][1] += 5*TICK
        for i in range(10, 16):
            beats[i][0] = max(beats[i][0], beats[i-1][1])
            beats[i][1] = beats[i][0]+80_000_000
        during = phases(data, False)["during"]
        self.assertEqual(len(during["scheduled_ms"]), 15)
        self.assertEqual(during["scheduled_ms"][1], 1160)
        self.assertEqual(during["echo_ms"][1], 80)

    def test_matched_trials(self):
        rows = [row(k) for k in "stock adaptive adaptive stock stock adaptive".split()]
        digest = "a"*64
        r = audit(rows, "step", digest)
        self.assertEqual(r["arms"][1]["windows"]["during"]["starts"], 45)
        for mode, sha in (("steady", digest), ("step-weak", digest),
                          ("fixed", digest), ("step", "b"*64)):
            with self.assertRaises(ValueError):
                audit(rows, mode, sha)
        for item in rows:
            item.update(compensation=False)
        audit(rows, "fixed", digest)
        rows[1]["rate"] = 85
        with self.assertRaises(ValueError):
            audit(rows, "fixed", digest)
        rows[1]["rate"] = 60
        rows[1]["changes"][1][2] += 100_000_000
        with self.assertRaises(ValueError):
            audit(rows, "fixed", digest)

    def test_reject_other_source_or_shared_network(self):
        with self.assertRaises(ValueError):
            render(b"changed source")
        with patch.dict(flow_step.os.environ, BENCH_PARENT_NET="parent"), \
             patch.object(flow_step.os, "readlink", return_value="parent"), \
             patch.object(flow_step.subprocess, "Popen") as start:
            with self.assertRaises(RuntimeError):
                flow_step.main()
            start.assert_not_called()
