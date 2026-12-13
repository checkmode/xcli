"""Offline opt-in must not alter any other exit or identity."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

DEPLOY = Path(__file__).resolve().parents[2] / "rewrite/deploy"
sys.path.insert(0, str(DEPLOY))
import fast_open


def fixture():
    return dict(
        outbounds=[
            dict(protocol="blackhole", tag="reject"),
            dict(
                protocol="socks",
                tag="chosen",
                settings=dict(servers=[dict(
                    address="192.0.2.1", port=1080,
                    users=[{"user": "fixture", "pass": "synthetic"}],
                )]),
            ),
            dict(protocol="http", tag="other"),
        ],
        routing=dict(rules=[dict(type="field", outboundTag="chosen", network="tcp")]),
    )


class FastOpen(unittest.TestCase):
    def test_summary(self):
        core = fixture()
        core["outbounds"].append(dict(protocol="socks",tag="other"))
        core["outbounds"].append(dict(protocol="socks",tag="broken",settings=None))
        expected = dict(socks=3,eligible=1,eligible_with_users=1,excluded=2)
        self.assertEqual(fast_open.summary(core),expected)
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder)/"input.json"
            src.write_text(json.dumps(core))
            cmd = [sys.executable,str(DEPLOY/"fast_open.py"),str(src),"--summary"]
            result = subprocess.run(cmd,capture_output=True,check=True)
            self.assertEqual(json.loads(result.stdout),expected)
            self.assertEqual(result.stderr,b"")
            self.assertEqual(list(Path(folder).iterdir()),[src])
            self.assertEqual(json.loads(src.read_text()),core)
        core["outbounds"][0]["tag"]="chosen"
        self.assertEqual(fast_open.summary(core)["eligible"],0)

    def test_managed_preflight_and_privacy(self):
        tag = "residential-01"
        entry = dict(tag=tag)
        settings = dict(residential_exits=[entry])
        proxy = dict(tag=tag, address="192.0.2.1", port=1080, protocol="socks")
        pool = dict(proxies=[proxy, dict(proxy, tag="residential-02", enabled=False),
                             dict(proxy, tag="residential-03", deleted_at=1)])
        core = fixture()
        out = core["outbounds"][1]
        out["tag"] = tag + "-exit"
        expected = dict(pool_socks=3, ready_off=1, configured_on=0, excluded=0, inactive=2)
        self.assertEqual(fast_open.managed_summary(core, settings, pool), expected)
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / name for name in ("core", "settings", "pool")]
            for path, value in zip(paths, (core, settings, pool)):
                path.write_text(json.dumps(value))
            before = [p.read_bytes() for p in paths]
            cmd = [sys.executable, str(DEPLOY / "fast_open.py"), paths[0], "--managed-summary", *paths[1:]]
            result = subprocess.run(cmd, capture_output=True, check=True)
            self.assertEqual(json.loads(result.stdout), expected)
            self.assertEqual(result.stderr, b"")
            self.assertEqual(before, [p.read_bytes() for p in paths])
            self.assertNotEqual(subprocess.run(cmd[:3]+[paths[0]]+cmd[3:], capture_output=True).returncode, 0)
        for change in (dict(entry=dict(entry, dynamic=True)), dict(port=1081), dict(port=True),
                       dict(tag="other"), dict(address="192.0.2.2"), dict(tcp_fast_open=True)):
            self.assertEqual(fast_open.managed_summary(core, settings, dict(proxies=[dict(proxy, **change)]))["excluded"], 1)
        for key, value in (("mux", {}), ("proxySettings", {}), ("streamSettings", {})):
            out[key] = value
            self.assertEqual(fast_open.managed_summary(core, settings, pool)["excluded"], 1)
            del out[key]
        out["streamSettings"] = {"sockopt": {"tcpFastOpen": True}}
        self.assertEqual(fast_open.managed_summary(core, settings, pool)["excluded"], 1)
        proxy["tcp_fast_open"] = True
        self.assertEqual(fast_open.managed_summary(core, settings, pool)["configured_on"], 1)
        out["streamSettings"]["sockopt"]["tcpFastOpen"] = 1
        self.assertEqual(fast_open.managed_summary(core, settings, pool)["excluded"], 1)
        pool["proxies"].append(proxy)
        self.assertEqual(fast_open.managed_summary(core, settings, pool)["excluded"], 2)

    def test_scope(self):
        original = fixture()
        result = fast_open.candidate(original, "chosen")
        self.assertEqual(original, fixture())
        self.assertEqual(
            result["outbounds"][1].pop("streamSettings"),
            {"sockopt": {"tcpFastOpen": True}},
        )
        self.assertEqual(original, result)

    def test_preserves_existing_options(self):
        original = fixture()
        original["outbounds"][1]["streamSettings"] = dict(
            sockopt=dict(domainStrategy="UseIPv4")
        )
        result = fast_open.candidate(original, "chosen")
        self.assertTrue(result["outbounds"][1]["streamSettings"]["sockopt"].pop("tcpFastOpen"))
        self.assertEqual(original, result)

    def test_refuses_other_protocols_duplicates_and_existing_policies(self):
        for tag in ("", "missing", "other", "reject"):
            with self.assertRaises(ValueError):
                fast_open.candidate(fixture(), tag)
        for change in [
            dict(protocol="http"),
            dict(proxySettings=dict(tag="other")),
            dict(mux=dict(enabled=True)),
            dict(settings=dict(servers=[])),
            dict(streamSettings=dict(security="tls")),
            dict(streamSettings=dict(network="ws")),
            dict(streamSettings=dict(sockopt=dict(tcpFastOpen=False))),
            dict(streamSettings=dict(sockopt=dict(dialerProxy="other"))),
        ]:
            core = fixture()
            core["outbounds"][1].update(change)
            with self.assertRaises(ValueError):
                fast_open.candidate(core, "chosen")
        core = fixture()
        core["outbounds"][0]["tag"] = "chosen"
        with self.assertRaises(ValueError):
            fast_open.candidate(core, "chosen")

    def test_private_output_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dst = Path(folder) / "input.json", Path(folder) / "candidate.json"
            src.write_text(json.dumps(fixture()))
            cmd = [sys.executable, str(DEPLOY / "fast_open.py"), str(src), str(dst), "--tag"]
            for tag, success in (("missing", False), ("chosen", True), ("chosen", False)):
                result = subprocess.run(cmd + [tag], capture_output=True)
                self.assertEqual(result.returncode == 0, success)
                self.assertNotIn(b"synthetic", result.stdout + result.stderr)
            self.assertEqual(dst.stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(dst.read_text()), fast_open.candidate(fixture(), "chosen"))
            self.assertEqual(json.loads(src.read_text()), fixture())
