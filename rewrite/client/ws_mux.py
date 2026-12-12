"""Opt in a dedicated Xray TCP client to VLESS WebSocket carrier reuse."""
import argparse
import copy
import ipaddress
import json
import os
from pathlib import Path


def only(items):
    if isinstance(items, list) and len(items) == 1 and isinstance(items[0], dict):
        return items[0]
    raise ValueError("expected a single entry")


def enable(config, concurrency=1):
    """Return an independent copy. Do not change routing, TLS or identities."""
    if type(concurrency) is not int or concurrency not in (1, 2, 4):
        raise ValueError("unsupported stream limit")
    result = copy.deepcopy(config)
    inbound = only(result["inbounds"])
    local = ipaddress.ip_address(inbound["listen"])
    settings = inbound.get("settings", {})
    tcp = (inbound["protocol"] == "socks" and settings.get("udp", False) is False) or (
        inbound["protocol"] == "dokodemo-door" and settings.get("network") == "tcp"
    )
    if not local.is_loopback or not tcp:
        raise ValueError("requires a loopback TCP client")
    outbound = only(result["outbounds"])
    stream = outbound["streamSettings"]
    user = only(only(outbound["settings"]["vnext"])["users"])
    if (
        outbound["protocol"] != "vless"
        or stream["network"] != "ws"
        or stream["security"] != "tls"
        or stream.get("tlsSettings", {}).get("allowInsecure", False) is not False
        or user.get("flow")
        or "mux" in outbound
    ):
        raise ValueError("incompatible transport or existing mux policy")
    outbound["mux"] = {"enabled": True, "concurrency": concurrency}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--concurrency",
        type=int,
        choices=(1, 2, 4),
        default=1,
        help="simultaneous streams per carrier (default: 1, reuse only when idle)",
    )
    args = parser.parse_args()
    try:
        payload = json.dumps(
            enable(
                json.loads(args.source.read_text(encoding="utf-8")), args.concurrency
            ),
            allow_nan=False,
            indent=2,
        )
    except (ValueError, TypeError, AttributeError, KeyError, OSError):
        parser.error(
            "expected a dedicated loopback TCP Xray client with one TLS VLESS WebSocket outbound and no mux policy"
        )
    try:
        with open(
            args.destination,
            "x",
            encoding="utf-8",
            opener=lambda name, flags: os.open(name, flags, 0o600),
        ) as out:
            out.write(payload + "\n")
    except OSError:
        parser.error("could not write a new output file")


if __name__ == "__main__":
    main()
