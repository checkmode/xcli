import base64
import contextlib
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import check_native as check
import run_edge_remote as runner

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "rewrite/client"))
import build_mux_trial


def fixture(budget, count=390):
    return dict(
        samples=[dict(seq=i+1, ms=225 if i % budget == 0 else 142, lag_ms=0.5,
                      carriers=[1+i//budget]) for i in range(count)],
        resources=[{k: dict(cpu=i/10, rss_kib=2048, fds=8) for k in check.NAMES}
                   for i in range((count+19)//20+1)],
        frequency=4, mux=1, early=True, edge_loss="0%", budget=budget,
        digest="a"*64, elapsed=count/4, throttles=0,
    )


class NativeTests(unittest.TestCase):
    def test_rollover_evidence_and_exact_schedule(self):
        rows = [fixture(k) for k in check.ORDER]
        results = check.compare(rows, "pairs")
        check.gate(results, "pairs")
        self.assertEqual(results[1]["control"]["changes"], [1, 129, 257, 385])
        self.assertEqual(results[1]["candidate"]["changes"], [1])
        for change in (dict(budget=128), dict(digest="b"*64), dict(throttles=1),
                       dict(resources=[]), dict(samples=[]), dict(elapsed=95)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check.compare(rows[:-1]+[dict(rows[-1], **change)], "pairs")
        rows[-1]["samples"][128].update(carriers=[2])
        with self.assertRaises(ValueError):
            check.gate(check.compare(rows, "pairs"), "pairs")

    def test_soak_requires_resource_counters(self):
        rows = [fixture(k, 7200) for k in (128, 1024)]
        pair, = check.compare(rows, "soak")
        check.gate([pair], "soak")
        self.assertEqual(len(pair["candidate"]["changes"]), 8)
        self.assertEqual(len(pair["control"]["changes"]), 57)
        rows[1]["resources"][-1]["core"]["cpu"] = 0
        with self.assertRaises(ValueError):
            check.compare(rows, "soak")

    def test_mixed_requires_all_verified_work(self):
        rows = [fixture(k) for k in check.ORDER]
        for r in rows:
            for s in r["samples"]:
                s.update(op="e")
                del s["carriers"]
            r.update(bulk=[dict(op="du"[i%2], seq=i*20+1, ms=400, lag_ms=0)
                           for i in range(20)],
                     bytes_per_transfer=1048576, heartbeat_ms=[60]*98)
        check.gate(check.compare(rows, "mixed"), "mixed")
        rows[1]["bulk"][2]["op"] = "u"
        with self.assertRaises(ValueError):
            check.compare(rows, "mixed")

    def test_pinned_source_and_explicit_upload(self):
        with self.assertRaises(ValueError):
            build_mux_trial.render(b"wrong version")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"fixture"
            data = b"\x7fELF" + b"synthetic"
            path.write_bytes(data)
            for args in (["lab", "native-cut"], ["lab", "baseline", "--trial-client", str(path)]):
                with (patch.object(sys, "argv", ["run"]+args),
                      patch.object(runner.subprocess, "run") as run,
                      contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit)):
                    runner.main()
                run.assert_not_called()
            with (patch.object(sys, "argv", ["run", "lab", "native-cut", "--trial-client", str(path)]),
                  patch.object(runner.subprocess, "run") as run):
                runner.main()
                job = json.loads(run.call_args.kwargs["input"])
            self.assertEqual(gzip.decompress(base64.b64decode(job["trial"])), data)
            self.assertEqual(job["digest"], hashlib.sha256(data).hexdigest())

    def test_aged_connections_must_drain_and_survive_independent_cut(self):
        rows = []
        for budget in (128, 1024):
            warm = dict(budget=budget, digest="a"*64, precondition=180,
                        opened_at=list(range(1, 181, budget)))
            rows.append(dict(**warm, ws_mux=1, layer="websocket", mixed=True, early=True,
                             cut_bulk=False, carriers=4, probe_carriers=2,
                             survivors=[False, True, True, True], interrupted=1, verified_new=10,
                             first_new_ms=224, fault_to_verified_ms=280))
            rows.append(dict(**warm, resume_ms=[225]+[142]*9, throttles=0,
                             idle=[dict(seconds=s, carriers=int(s < 35)) for s in (0, 8, 18, 35)]))
        check.compare(rows, "aged")
        rows[-1]["idle"][-1]["carriers"] = 1
        with self.assertRaises(ValueError):
            check.compare(rows, "aged")
        rows[-1]["idle"][-1]["carriers"] = 0
        rows[2]["survivors"][1] = False
        with self.assertRaises(ValueError):
            check.compare(rows, "aged")
