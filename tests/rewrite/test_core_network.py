"""Do not change listener families outside the managed IPv4 panel."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "rewrite/deploy"))
import core_network


class CoreNetwork(unittest.TestCase):
    def setUp(self):
        self.template = (ROOT / "rewrite/deploy/xcli-core.service.example").read_text()
        self.dns = "nameserver 1.1.1.1\n"
        self.core = {
            "api": {"listen": "127.0.0.1:10085"},
            "inbounds": [
                {
                    "listen": "127.0.0.1",
                    "streamSettings": {
                        "security": "reality",
                        "realitySettings": {"target": "fixture.example:443"},
                    },
                },
                {"listen": "0.0.0.0"},
            ],
            "outbounds": [
                {
                    "protocol": "freedom",
                    "streamSettings": {"sockopt": {"domainStrategy": "UseIPv4"}},
                },
                {
                    "protocol": "socks",
                    "settings": {"servers": [{"address": "192.0.2.1"}]},
                },
            ],
        }

    def unit(self, dual=False):
        return core_network.unit_text(self.template, self.core, self.dns, dual)

    @patch("core_network.socket.getaddrinfo", return_value=[object()])
    def test_ipv4_core_only(self, resolve):
        unit = self.unit()
        self.assertEqual(unit.replace(core_network.IPV4_ONLY, ""), self.template)
        self.assertEqual(unit.count(core_network.IPV4_ONLY), 1)
        resolve.assert_called_once_with(
            "fixture.example",
            443,
            core_network.socket.AF_INET,
            core_network.socket.SOCK_STREAM,
        )

    @patch("core_network.socket.getaddrinfo", return_value=[object()])
    def test_dual_stack_and_ipv6_listener_unchanged(self, resolve):
        self.assertEqual(self.unit(True), self.template)
        self.core["inbounds"][1]["listen"] = "::"
        self.assertEqual(self.unit(), self.template)
        resolve.assert_not_called()

    @patch("core_network.socket.getaddrinfo", side_effect=OSError)
    def test_keep_template_when_target_unavailable(self, resolve):
        self.assertEqual(self.unit(), self.template)
        resolve.assert_called_once()

    @patch("core_network.socket.getaddrinfo", return_value=[object()])
    def test_resolver_or_exit_requires_ipv6(self, resolve):
        for dns in [
            "",
            "nameserver",
            "nameserver ::1",
            "nameserver 1.1.1.1\nnameserver 2001:db8::1",
        ]:
            self.dns = dns
            self.assertEqual(self.unit(), self.template)
        self.dns = "nameserver 1.1.1.1"
        self.core["outbounds"][1]["settings"]["servers"][0]["address"] = "2001:db8::2"
        self.assertEqual(self.unit(), self.template)
        resolve.assert_not_called()
