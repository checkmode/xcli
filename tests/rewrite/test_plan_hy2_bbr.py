import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "rewrite/deploy/plan_hy2_bbr.py"
spec = importlib.util.spec_from_file_location("plan_hy2_bbr", SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class Planner(unittest.TestCase):
    def setUp(self):
        self.settings = dict(hysteria2_primary_brutal=True, hysteria2_port=8443,
                             hysteria2_brutal_port=0, hysteria2_brutal_mbps=60,
                             client_policies={"u": {"ai_outbound": "hysteria2-brutal"}})
        self.params = dict(congestion="force-brutal", brutalUp="60 mbps")
        self.entry = dict(tag="hysteria2", protocol="hysteria", port=8443,
                          settings=dict(version=2, clients=[dict(auth="private-example")]),
                          streamSettings=dict(network="hysteria", security="tls",
                                              hysteriaSettings=dict(version=2),
                                              finalmask=dict(quicParams=self.params)))
        self.core = dict(inbounds=[dict(tag="reality"), self.entry],
                         routing=dict(rules=[dict(outboundTag="residential-01")]),
                         dns=dict(servers=["localhost"]))

    def pair(self):
        return tuple(json.dumps(v).encode() for v in (self.settings, self.core))

    def test_roundtrip(self):
        pair = tool.plan(*self.pair())
        self.assertEqual(list(map(json.loads, tool.plan(*pair, rollback=True))), [self.settings, self.core])
        self.settings.update(hysteria2_primary_bbr=True, hysteria2_primary_brutal=False)
        self.params.update(congestion="bbr")
        self.assertEqual(list(map(json.loads, pair)), [self.settings, self.core])
        with self.assertRaises(ValueError):
            tool.plan(*pair)

    def test_mismatch(self):
        for obj, key, value in [
            (self.settings, "hysteria2_primary_brutal", 1),
            (self.settings, "hysteria2_primary_bbr", True),
            (self.settings, "hysteria2_brutal_port", False),
            (self.settings, "hysteria2_brutal_port", 8444),
            (self.settings, "hysteria2_brutal_mbps", 40),
            (self.params, "bbrProfile", "aggressive"),
            (self.params, "congestion", "reno"),
            (self.entry, "port", 8444),
            (self.entry["settings"], "version", 1),
            (self.entry["streamSettings"], "security", "none"),
            (self.core, "inbounds", [self.entry, self.entry]),
            (self.core, "inbounds", [self.entry, dict(tag="hysteria2-brutal")]),
        ]:
            old = obj.get(key)
            obj[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                tool.plan(*self.pair())
            if old is None:
                del obj[key]
            else:
                obj[key] = old
        with self.assertRaises(ValueError):
            tool.plan(self.pair()[0], self.pair()[1].replace(b'"port":', b'"port":0,"port":'))
        with self.assertRaises(ValueError):
            tool.plan(*self.pair(), rollback=True)

    def test_private_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inputs = [root/"s", root/"c"]
            for path, data in zip(inputs, self.pair()):
                path.write_bytes(data)
            out = root/"out"
            for args, code in [([], 0), (["--output", out], 0), (["--output", out], 2)]:
                r = subprocess.run([sys.executable, SCRIPT, *inputs, *args], capture_output=True)
                self.assertEqual(r.returncode, code)
                self.assertNotIn(b"private-example", r.stdout+r.stderr)
                if not args:
                    self.assertEqual(set(root.iterdir()), set(inputs))
            self.assertEqual(out.stat().st_mode & 0o777, 0o700)
            for path in out.iterdir():
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(tuple(p.read_bytes() for p in inputs), self.pair())
            self.assertEqual(tuple((out/f).read_bytes() for f in ("settings.json","core.json")),
                             tool.plan(*self.pair()))
