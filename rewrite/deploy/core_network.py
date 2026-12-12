"""Select socket families for the standalone XCLI panel core only.

The managed firewall rejects new IPv6 connections from xgateway. On hosts
with IPv4-only core listeners, decline IPv6 sockets immediately instead of
waiting for a dual-stack dial to fall back. Keep dual-stack installations,
node supervisors and custom configurations unchanged.
"""
import ipaddress
import json
from pathlib import Path
import socket
import sys

IPV4_ONLY = "RestrictAddressFamilies=AF_INET AF_UNIX\n"


def ipv4_only(core, resolv_conf):
    """Fail closed on unrecognised deployments or unavailable IPv4 targets."""
    try:
        nameservers = [
            line.split()[1]
            for line in resolv_conf.splitlines()
            if line.split()[:1] == ["nameserver"]
        ]
        if not nameservers or any(
            ipaddress.ip_address(ip).version != 4 for ip in nameservers
        ):
            return False
        if core.get("dns") or core["api"]["listen"] != "127.0.0.1:10085":
            return False
        targets = []
        for entry in core["inbounds"]:
            if entry["listen"] not in ("127.0.0.1", "0.0.0.0"):
                return False
            stream = entry.get("streamSettings", {})
            if stream.get("security") == "reality":
                name, sep, port = stream["realitySettings"]["target"].rpartition(":")
                if not sep or not name or ":" in name or port != "443":
                    return False
                targets.append(name)
        for outbound in core["outbounds"]:
            kind = outbound["protocol"]
            if kind in ("socks", "http"):
                for server in outbound["settings"]["servers"]:
                    ipaddress.IPv4Address(server["address"])
            elif kind == "freedom":
                if outbound["streamSettings"]["sockopt"]["domainStrategy"] != "UseIPv4":
                    return False
            elif kind != "blackhole":
                return False
        return bool(targets) and all(
            socket.getaddrinfo(name, 443, socket.AF_INET, socket.SOCK_STREAM)
            for name in targets
        )
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OSError):
        return False


def unit_text(template, core, resolv_conf, ipv6):
    if ipv6 or not ipv4_only(core, resolv_conf):
        return template
    if template.count("[Service]\n") != 1 or "RestrictAddressFamilies=" in template:
        raise ValueError("Unexpected XCLI core unit template")
    return template.replace("[Service]\n", "[Service]\n" + IPV4_ONLY)


if __name__ == "__main__":
    # Emit a candidate only. Never edit or restart a running installation.
    if len(sys.argv) != 2:
        sys.exit("Usage: core_network.py PATH_TO_CORE_JSON")
    config = json.loads(Path(sys.argv[1]).read_text())
    if not ipv4_only(config, Path("/etc/resolv.conf").read_text()):
        sys.exit("No change: IPv4-only core requirements not met")
    print("[Service]\nRestrictAddressFamilies=\n" + IPV4_ONLY, end="")
