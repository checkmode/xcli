"""Opt in a dedicated Xray TCP client to VLESS WebSocket optimizations."""
import argparse
import copy
import ipaddress
import json
import os
import re
from pathlib import Path


def only(items):
    if isinstance(items, list) and len(items) == 1 and isinstance(items[0], dict):
        return items[0]
    raise ValueError("expected a single entry")


def _validated_copy(config):
    """Return an independent copy. Do not change routing, TLS or identities."""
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
    return result


def enable(config, concurrency=1):
    if type(concurrency) is not int or concurrency not in (1, 2, 4):
        raise ValueError("unsupported stream limit")
    result = _validated_copy(config)
    result["outbounds"][0]["mux"] = {"enabled": True, "concurrency": concurrency}
    return result


def early_data(config):
    """Opt into Xray WS early data on an explicit, plain path with verified TLS."""
    result = _validated_copy(config)
    stream = result["outbounds"][0]["streamSettings"]
    ws = stream["wsSettings"]
    path = ws["path"]
    headers = ws.get("headers", {})
    if (
        not isinstance(path, str)
        or not re.fullmatch(r"/[a-zA-Z0-9._~/-]*", path)
        or "//" in path
        or any(part in (".", "..") for part in path.split("/"))
        or not isinstance(headers, dict)
        or any(key.lower() == "sec-websocket-protocol" for key in headers)
    ):
        raise ValueError("requires a plain WebSocket path without a subprotocol")
    ws["path"] = path + "?ed=2048"
    return result


def idle_reuse(config, *, early=False):
    """Dedicated backup, one live stream per carrier, optional early data."""
    return enable(early_data(config) if early else config, 1)


def interactive(config, port, *, early=False, linux_rto=False):
    """Keep the default path intact and opt a second loopback port into reuse."""
    candidate = idle_reuse(config, early=early)
    inbound = candidate["inbounds"][0]
    outbound = candidate["outbounds"][0]
    if (
        type(port) is not int
        or not 1 <= port <= 65535
        or type(inbound.get("port")) is not int
        or not 1 <= inbound["port"] <= 65535
        or inbound["port"] == port
        or "allocate" in inbound
        or "routing" in config
        or "reverse" in config
        or "api" in config
        or "proxySettings" in outbound
        or inbound.get("settings", {}).get("followRedirect")
        or outbound["streamSettings"].get("sockopt", {}).get("dialerProxy")
        or inbound.get("tag") == "interactive-in"
        or outbound.get("tag") == "interactive-out"
    ):
        raise ValueError("requires a distinct port and a single unrouted path")
    inbound.update(tag="interactive-in", port=port)
    outbound.update(tag="interactive-out")
    if linux_rto:
        stream = outbound["streamSettings"]
        if any(key.lower() == "sockopt" and key != "sockopt" for key in stream):
            raise ValueError("ambiguous socket options")
        options = stream.setdefault("sockopt", {})
        if any(key.lower() == "customsockopt" for key in options):
            raise ValueError("cannot combine with existing custom socket options")
        # Linux TCP_RTO_MIN_US. Only the cloned interactive dialer is changed.
        options["customSockopt"] = [
            dict(system="linux", network="tcp", level="6", opt="45",
                 type="int", value="60000")
        ]
    result = copy.deepcopy(config)
    result["inbounds"].append(inbound)
    result["outbounds"].append(outbound)
    result["routing"] = dict(
        rules=[
            dict(
                type="field",
                inboundTag=["interactive-in"],
                network="tcp",
                outboundTag="interactive-out",
            )
        ]
    )
    return result


def hybrid(config, port, bulk_path):
    """Opt into a preconfigured XHTTP sibling of the same TLS endpoint."""
    result = interactive(config, port)
    bulk, short = result["outbounds"]
    stream = bulk["streamSettings"]
    tls = stream.get("tlsSettings", {})
    ws = stream.get("wsSettings", {})
    path = ws.get("path")

    def plain(value):
        return (
            isinstance(value, str)
            and re.fullmatch(r"/[a-zA-Z0-9._~/-]*", value)
            and "//" not in value
            and not any(part in (".", "..") for part in value.split("/"))
        )

    if (
        set(stream) - {"network", "security", "tlsSettings", "wsSettings", "sockopt"}
        or set(ws) != {"path"}
        or not plain(path)
        or not plain(bulk_path)
        or not bulk_path.endswith("/")
        or bulk_path == "/"
        or path.startswith(bulk_path)
        or tls.get("alpn", ["http/1.1"]) != ["http/1.1"]
    ):
        raise ValueError("requires plain WebSocket and separate XHTTP paths")
    # Retain the endpoint, identity, TLS verification and socket options.
    short["streamSettings"].setdefault("tlsSettings", {})["alpn"] = ["http/1.1"]
    stream.setdefault("tlsSettings", {})["alpn"] = ["h2"]
    del stream["wsSettings"]
    stream.update(network="xhttp", xhttpSettings=dict(path=bulk_path, mode="stream-one"))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--early-data",
        action="store_true",
        help="place initial bytes in the TLS WebSocket upgrade header, without Mux "
        "unless --interactive-port or --idle-reuse is specified. Only use with trusted proxies "
        "that exclude this header from logs",
    )
    parser.add_argument(
        "--bulk-xhttp-path",
        help="experimental XHTTP path on the same TLS endpoint for the original "
        "port. Requires --interactive-port and a matching server route",
    )
    parser.add_argument(
        "--linux-rto-60ms", action="store_true",
        help="experimental Linux TCP_RTO_MIN_US for interactive dials only. "
        "Requires a compatible target kernel and no custom socket options",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--idle-reuse", action="store_true",
        help="reuse idle carriers on this dedicated port, one active stream per carrier",
    )
    mode.add_argument(
        "--interactive-port",
        type=int,
        help="add a separate loopback port for idle reuse, keeping the original port",
    )
    mode.add_argument(
        "--concurrency",
        type=int,
        choices=(1, 2, 4),
        help="simultaneous streams per carrier (default: 1, reuse only when idle)",
    )
    args = parser.parse_args()
    if args.bulk_xhttp_path is not None and (args.interactive_port is None or args.early_data):
        parser.error("--bulk-xhttp-path requires --interactive-port without early data")
    if args.linux_rto_60ms and (args.interactive_port is None or args.bulk_xhttp_path is not None):
        parser.error("--linux-rto-60ms requires --interactive-port without hybrid mode")
    if args.early_data and args.concurrency is not None:
        parser.error("--early-data conflicts with --concurrency")
    try:
        source = json.loads(args.source.read_text(encoding="utf-8"))
        if args.bulk_xhttp_path is not None:
            result = hybrid(source, args.interactive_port, args.bulk_xhttp_path)
        elif args.interactive_port is not None:
            result = interactive(source, args.interactive_port, early=args.early_data,
                                 linux_rto=args.linux_rto_60ms)
        elif args.idle_reuse:
            result = idle_reuse(source, early=args.early_data)
        elif args.early_data:
            result = early_data(source)
        else:
            result = enable(source, args.concurrency or 1)
        payload = json.dumps(result, allow_nan=False, indent=2)
    except (ValueError, TypeError, AttributeError, KeyError, OSError):
        parser.error(
            "expected a dedicated loopback TCP Xray client with one TLS VLESS "
            "WebSocket outbound and no mux policy. A separate port requires "
            "an unrouted profile. Hybrid needs plain paths and an XHTTP path ending in /"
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
