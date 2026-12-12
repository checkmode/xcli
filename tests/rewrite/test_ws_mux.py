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
