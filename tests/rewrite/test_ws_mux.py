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
    def test_linux_rto_only_on_interactive_clone(self):
        source = fixture()
        del source["routing"]
        stream = source["outbounds"][0]["streamSettings"]
        stream["sockopt"] = dict(tcpNoDelay=True)
        plain = ws_mux.interactive(source, 1081, early=True)
        result = ws_mux.interactive(source, 1081, early=True, linux_rto=True)
        options = result["outbounds"][1]["streamSettings"]["sockopt"]
        self.assertEqual(options.pop("customSockopt"), [
            dict(system="linux", network="tcp", level="6", opt="45",
                 type="int", value="60000")])
        self.assertEqual(result, plain)
        self.assertEqual(result["outbounds"][0], source["outbounds"][0])
        for key in ("customSockopt", "customSockOpt"):
            stream["sockopt"] = {key: []}
            with self.assertRaises(ValueError):
                ws_mux.interactive(source, 1081, linux_rto=True)

    def test_linux_timer_cli(self):
        source = fixture()
        del source["routing"]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "source.json"
            path.write_text(json.dumps(source))
            out = Path(temp) / "result.json"
            cmd = [sys.executable, ws_mux.__file__, path, out, "--linux-rto-60ms"]
            for flags in ([], ["--interactive-port", "1081", "--bulk-xhttp-path", "/h/"]):
                self.assertEqual(subprocess.run(cmd + flags, capture_output=True).returncode, 2)
                self.assertFalse(out.exists())
            subprocess.run(cmd + ["--interactive-port", "1081"], check=True)
            self.assertEqual(json.loads(out.read_text()),
                             ws_mux.interactive(source, 1081, linux_rto=True))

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

    def test_early_data_only_preserves_routing_and_identity(self):
        source = fixture()
        result = ws_mux.early_data(source)
        ws = result["outbounds"][0]["streamSettings"]["wsSettings"]
        self.assertEqual(ws["path"], "/fixture?ed=2048")
        ws["path"] = "/fixture"
        self.assertEqual(result, source)
        self.assertEqual(source, fixture())

    def test_early_data_is_limited_to_interactive_port(self):
        source = fixture()
        del source["routing"]
        ordinary = ws_mux.interactive(source, 1081)
        candidate = ws_mux.interactive(source, 1081, early=True)
        default, short = candidate["outbounds"]
        self.assertEqual(default, source["outbounds"][0])
        self.assertEqual(short["mux"]["concurrency"], 1)
        ws = short["streamSettings"]["wsSettings"]
        self.assertEqual(ws["path"], "/fixture?ed=2048")
        ws["path"] = "/fixture"
        self.assertEqual(candidate, ordinary)

    def test_early_data_refuses_complex_paths_and_header_conflicts(self):
        for path in (
            None, "", "fixture", "//host", "/a//b", "/a/../b", "/a b",
            "/a?x=y", "/a?ed=1", "/a%2fb", "/a#x", "/a\n",
        ):
            data = fixture()
            data["outbounds"][0]["streamSettings"]["wsSettings"]["path"] = path
            with self.subTest(path=path), self.assertRaises(ValueError):
                ws_mux.early_data(data)
        data = fixture()
        stream = data["outbounds"][0]["streamSettings"]
        stream["wsSettings"]["headers"] = {"SEC-websocket-Protocol": "fixture"}
        with self.assertRaises(ValueError):
            ws_mux.early_data(data)
        del stream["wsSettings"]["headers"]
        stream["tlsSettings"]["allowInsecure"] = True
        with self.assertRaises(ValueError):
            ws_mux.early_data(data)

    def test_idle_backup_is_explicit_and_single_stream(self):
        src = fixture()
        self.assertEqual(ws_mux.idle_reuse(src), ws_mux.enable(src, 1))
        expected = ws_mux.enable(ws_mux.early_data(src), 1)
        self.assertEqual(ws_mux.idle_reuse(src, early=True), expected)
        self.assertEqual(src, fixture())
        with tempfile.TemporaryDirectory() as root:
            source, dest = Path(root) / "source.json", Path(root) / "client.json"
            source.write_text(json.dumps(src))
            command = [sys.executable, str(CLIENT / "ws_mux.py"), str(source), str(dest),
                       "--idle-reuse", "--early-data"]
            for flags in (["--interactive-port", "1081"], ["--concurrency", "2"]):
                self.assertNotEqual(subprocess.run(command + flags, capture_output=True).returncode, 0)
                self.assertFalse(dest.exists())
            subprocess.run(command, check=True)
            self.assertEqual(json.loads(dest.read_text()), expected)
            self.assertEqual(dest.stat().st_mode & 0o777, 0o600)

    def test_early_data_cli_is_explicit(self):
        with tempfile.TemporaryDirectory() as root:
            source, dest = Path(root) / "source.json", Path(root) / "client.json"
            source.write_text(json.dumps(fixture()))
            command = [
                sys.executable, str(CLIENT / "ws_mux.py"), str(source),
                str(dest), "--early-data",
            ]
            conflict = subprocess.run(command + ["--concurrency", "1"], capture_output=True)
            self.assertNotEqual(conflict.returncode, 0)
            self.assertFalse(dest.exists())
            subprocess.run(command, check=True)
            self.assertEqual(json.loads(dest.read_text()), ws_mux.early_data(fixture()))
            self.assertEqual(dest.stat().st_mode & 0o777, 0o600)

    def test_hybrid_preserves_identity_tls_and_probe_isolation(self):
        src = fixture()
        del src["routing"]
        stream = src["outbounds"][0]["streamSettings"]
        stream["sockopt"] = dict(tcpKeepAliveInterval=10)
        stream["tlsSettings"].update(alpn=["http/1.1"], certificates=[dict(usage="verify")])
        before = json.dumps(src)
        result = ws_mux.hybrid(src, 1081, "/fixture/")
        self.assertEqual(json.dumps(src), before)
        expected = ws_mux.interactive(src, 1081)
        bulk = expected["outbounds"][0]["streamSettings"]
        del bulk["wsSettings"]
        bulk["network"] = "xhttp"
        bulk["tlsSettings"]["alpn"] = ["h2"]
        bulk["xhttpSettings"] = dict(path="/fixture/", mode="stream-one")
        self.assertEqual(result, expected)
        self.assertEqual(result["outbounds"][1]["streamSettings"], stream)

    def test_hybrid_rejects_ambiguous_paths_and_protocols(self):
        src = fixture()
        del src["routing"]
        for path in ("", "/", "x/", "/a//", "/../", "/a?ed=1/", "/a", 1, None):
            with self.subTest(path=path), self.assertRaises(ValueError):
                ws_mux.hybrid(src, 1081, path)
        for change in (
            dict(wsSettings=dict(path="/fixture/", headers={})),
            dict(wsSettings=dict(path="/fixture/a")),
            dict(wsSettings=dict(path="/fixture?ed=2048")),
            dict(tlsSettings=dict(alpn=["h3"])),
            dict(xhttpSettings=dict(mode="auto")),
        ):
            probe = fixture()
            del probe["routing"]
            probe["outbounds"][0]["streamSettings"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                ws_mux.hybrid(probe, 1081, "/fixture/")

    def test_hybrid_cli_is_opt_in_and_never_replaces_output(self):
        src = fixture()
        del src["routing"]
        with tempfile.TemporaryDirectory() as root:
            source, dest = Path(root) / "client", Path(root) / "candidate"
            source.write_text(json.dumps(src))
            command = [
                sys.executable, str(CLIENT / "ws_mux.py"), str(source), str(dest),
                "--bulk-xhttp-path", "/bulk/",
            ]
            for flags in ([], ["--interactive-port", "1081", "--early-data"]):
                failed = subprocess.run(command + flags, capture_output=True)
                self.assertNotEqual(failed.returncode, 0)
                self.assertFalse(dest.exists())
            command.extend(["--interactive-port", "1081"])
            subprocess.run(command, check=True)
            self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            self.assertEqual(json.loads(dest.read_text()), ws_mux.hybrid(src, 1081, "/bulk/"))
