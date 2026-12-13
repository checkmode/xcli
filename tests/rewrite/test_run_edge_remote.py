"""Exercise command construction without contacting an SSH server."""
import contextlib
import io
import json
import sys
import unittest
from unittest.mock import patch

import run_edge_remote as runner


class RemoteRunner(unittest.TestCase):
    def test_stdin_carries_only_fixture_sources_and_parameters(self):
        args = [
            "run_edge_remote.py", "lab", "cold-split",
            "--parent", "/var/tmp/test path", "--xray", "/opt/custom/xray",
        ]
        with patch.object(sys, "argv", args), patch.object(runner.subprocess, "run") as run:
            run.return_value.returncode = 17
            self.assertEqual(runner.main(), 17)
        command, = run.call_args.args
        self.assertEqual(command[-3:-1], ["--", "lab"])
        self.assertNotIn("/var/tmp/test path", command[-1])
        job = json.loads(run.call_args.kwargs["input"])
        self.assertEqual(job["mode"], "cold-split")
        self.assertEqual(job["parent"], "/var/tmp/test path")
        self.assertEqual(job["xray"], "/opt/custom/xray")
        self.assertEqual(set(job["files"]), {
            "tests/rewrite/benchmark_edge.sh", "tests/rewrite/flow_step.py", "tests/rewrite/benchmark_forward.py", "tests/rewrite/exit_reserve.py", "tests/rewrite/demand_schedule.py",
            "rewrite/client/transport_breaker.py", "rewrite/client/ws_mux.py", "rewrite/deploy/fast_open.py",
        })

    def test_no_cross_role_binary(self):
        for flags in (["dial-cut"], ["dial-pairs", "--trial-client", "x"],
                      ["native-weak", "--trial-server", "x"],
                      ["reserve-clean", "--trial-server", "x"]):
            with (
                patch.object(sys, "argv", ["runner", "lab", *flags]),
                patch.object(runner.subprocess, "run") as run,
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                runner.main()
            run.assert_not_called()

    def test_rejects_options_and_relative_paths_before_ssh(self):
        for args in (["-x", "cold-ws"], ["lab", "cold-ws", "--parent", "relative"]):
            with (
                patch.object(sys, "argv", ["run_edge_remote.py", *args]),
                patch.object(runner.subprocess, "run") as run,
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                runner.main()
            run.assert_not_called()
