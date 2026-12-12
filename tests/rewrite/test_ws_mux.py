"""Offline client opt-in must preserve the complete original routing policy."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLIENT = Path(__file__).resolve().parents[2] / "rewrite/client"
sys.path.insert(0, str(CLIENT))
import ws_mux


def fixture():
    return dict(
        inbounds=[
            dict(
                protocol="socks",
                listen="127.0.0.1",
                port=1080,
                settings=dict(udp=False),
            )
        ],
        outbounds=[
            dict(
                tag="fixed",
                protocol="vless",
                settings=dict(
                    vnext=[
                        dict(
                            address="example.org",
                            port=443,
                            users=[dict(id="synthetic")],
                        )
                    ]
                ),
                streamSettings=dict(
                    network="ws",
                    security="tls",
                    tlsSettings=dict(serverName="example.org"),
                    wsSettings=dict(path="/fixture"),
                ),
            )
        ],
        routing=dict(rules=[dict(type="field", network="tcp", outboundTag="fixed")]),
    )


class MuxClient(unittest.TestCase):
    def test_only_mux_changes(self):
        source = fixture()
        result = ws_mux.enable(source)
        self.assertEqual(
            result["outbounds"][0].pop("mux"), dict(enabled=True, concurrency=1)
        )
        self.assertEqual(source, fixture())
        self.assertEqual(result, source)

    def test_sharing_requires_explicit_concurrency(self):
        for limit in (1, 2, 4):
            result = ws_mux.enable(fixture(), limit)
            self.assertEqual(
                result["outbounds"][0]["mux"], dict(enabled=True, concurrency=limit)
            )
        for limit in (0, -1, 3, 8, True, "1", None):
            with self.assertRaises(ValueError):
                ws_mux.enable(fixture(), limit)

    def test_rejects_incompatible_profiles(self):
        for key, value in [
            ("network", "tcp"),
            ("security", "reality"),
            ("tlsSettings", {"allowInsecure": True}),
        ]:
            data = fixture()
            data["outbounds"][0]["streamSettings"][key] = value
            with self.assertRaises(ValueError):
                ws_mux.enable(data)
        for mutate in [
            lambda cfg: cfg["inbounds"][0].update(listen="0.0.0.0"),
            lambda cfg: cfg["inbounds"][0]["settings"].update(udp=True),
            lambda cfg: cfg["outbounds"].append(dict(protocol="freedom")),
            lambda cfg: cfg["outbounds"][0].update(mux=dict(enabled=False)),
            lambda cfg: cfg["outbounds"][0]["settings"]["vnext"][0]["users"][0].update(
                flow="xtls-rprx-vision"
            ),
        ]:
            data = fixture()
            mutate(data)
            with self.assertRaises(ValueError):
                ws_mux.enable(data)

    def test_private_new_file_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            source, dest = Path(root) / "source.json", Path(root) / "candidate.json"
            source.write_text(json.dumps(fixture()))
            command = [
                sys.executable,
                str(CLIENT / "ws_mux.py"),
                str(source),
                str(dest),
            ]
            subprocess.run(command, check=True)
            self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
            saved = dest.read_bytes()
            self.assertEqual(json.loads(saved), ws_mux.enable(fixture()))
            result = subprocess.run(command, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(b"synthetic", result.stderr)
            self.assertEqual(dest.read_bytes(), saved)

    def test_interactive_preserves_default_and_uses_same_exit(self):
        source = fixture()
        del source["routing"]
        source["inbounds"][0]["settings"].update(
            auth="password", accounts=[{"user": "fixture", "pass": "local"}]
        )
        result = ws_mux.interactive(source, 1081)
        original, extra = result["inbounds"]
        self.assertEqual(original, source["inbounds"][0])
        self.assertEqual(extra, dict(original, port=1081, tag="interactive-in"))
        default, short = result["outbounds"]
        self.assertEqual(default, source["outbounds"][0])
        self.assertEqual(
            short,
            dict(default, tag="interactive-out", mux=dict(enabled=True, concurrency=1)),
        )
        self.assertEqual(
            result["routing"]["rules"],
            [
                dict(
                    type="field",
                    inboundTag=[extra["tag"]],
                    network="tcp",
                    outboundTag=short["tag"],
                )
            ],
        )
        self.assertNotIn("routing", source)
        self.assertEqual(len(source["inbounds"]), 1)
        self.assertEqual(len(source["outbounds"]), 1)

    def test_interactive_refuses_ambiguous_routes_and_ports(self):
        source = fixture()
        with self.assertRaises(ValueError):
            ws_mux.interactive(source, 1081)
        del source["routing"]
        for port in (0, -1, True, "1081", 1080, 65536):
            with self.assertRaises(ValueError):
                ws_mux.interactive(source, port)
        for key, value in [
            ("inbounds", dict(tag="interactive-in")),
            ("inbounds", dict(port="1080-1090")),
            ("outbounds", dict(tag="interactive-out")),
            ("outbounds", dict(proxySettings=dict(tag="chain"))),
        ]:
            data = fixture()
            del data["routing"]
            data[key][0].update(value)
            with self.assertRaises(ValueError):
                ws_mux.interactive(data, 1081)

    def test_separate_port_cli(self):
        with tempfile.TemporaryDirectory() as root:
            source, dest = Path(root) / "source.json", Path(root) / "candidate.json"
            data = fixture()
            del data["routing"]
            source.write_text(json.dumps(data))
            command = [
                sys.executable,
                str(CLIENT / "ws_mux.py"),
                str(source),
                str(dest),
                "--interactive-port",
                "1081",
            ]
            conflict = subprocess.run(command + ["--concurrency", "2"], capture_output=True)
            self.assertNotEqual(conflict.returncode, 0)
            self.assertFalse(dest.exists())
            subprocess.run(command, check=True)
            self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(dest.read_text()), ws_mux.interactive(data, 1081))
