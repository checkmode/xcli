"""Generate a private candidate enabling TCP Fast Open for one fixed SOCKS exit."""
import argparse
import copy
import json
import os
import re
from pathlib import Path


def candidate(core, tag):
    """Only plain TCP SOCKS outbounds with one destination are supported."""
    result = copy.deepcopy(core)
    matches = [item for item in result["outbounds"] if item.get("tag") == tag]
    if not tag or len(matches) != 1:
        raise ValueError("expected one outbound tag")
    outbound = matches[0]
    servers = outbound.get("settings", {}).get("servers")
    if (
        outbound.get("protocol") != "socks"
        or not isinstance(servers, list)
        or len(servers) != 1
        or not servers[0].get("address")
        or type(servers[0].get("port")) is not int
        or not 1 <= servers[0]["port"] <= 65535
        or "proxySettings" in outbound
        or "mux" in outbound
    ):
        raise ValueError("expected one plain SOCKS exit")
    stream = outbound.setdefault("streamSettings", {})
    if (
        stream.get("network", "tcp") not in ("tcp", "raw")
        or stream.get("security", "none") != "none"
        or set(stream) - {"network", "security", "sockopt"}
    ):
        raise ValueError("unexpected transport")
    options = stream.setdefault("sockopt", {})
    if not isinstance(options, dict) or any(
        key.lower() in ("tcpfastopen", "dialerproxy") for key in options
    ):
        raise ValueError("existing dial policy")
    options["tcpFastOpen"] = True
    return result


def summary(core):
    """Count structurally eligible exits without emitting identifiers or endpoints."""
    outbounds = core["outbounds"]
    if not isinstance(outbounds, list) or not all(isinstance(o, dict) for o in outbounds):
        raise ValueError("invalid outbound list")
    result = dict(socks=0, eligible=0, eligible_with_users=0, excluded=0)
    for outbound in outbounds:
        if outbound.get("protocol") != "socks":
            continue
        result["socks"] += 1
        tag = outbound.get("tag")
        try:
            if not isinstance(tag, str):
                raise ValueError("invalid tag")
            # Include colliding tags, but never copy unrelated configuration.
            candidate({"outbounds": [o for o in outbounds if o.get("tag") == tag]}, tag)
        except (AttributeError, KeyError, TypeError, ValueError):
            result["excluded"] += 1
            continue
        result["eligible"] += 1
        if outbound["settings"]["servers"][0].get("users"):
            result["eligible_with_users"] += 1
    return result


def managed_state(proxy, proxies, entries, outbounds):
    """Read-only preflight for the panel's narrower fixed-proxy policy."""
    tag = proxy.get("tag")
    if not isinstance(tag, str) or not re.fullmatch(r"residential-[0-9]{2}", tag):
        return "excluded"
    if sum(p.get("tag") == tag for p in proxies) != 1:
        return "excluded"
    entry, = [e for e in entries if e.get("tag") == tag]
    saved = proxy.get("entry", entry)
    if saved.get("tag") != tag or any(e.get("dynamic", False) is not False for e in (entry, saved)):
        return "excluded"
    out, = [o for o in outbounds if o.get("tag") == tag + "-exit"]
    if out.get("protocol") != "socks" or "mux" in out or "proxySettings" in out:
        return "excluded"
    server, = out["settings"]["servers"]
    if not isinstance(proxy["address"], str) or not proxy["address"] or proxy["address"] != server["address"]:
        return "excluded"
    if (type(proxy["port"]) is not int or type(server["port"]) is not int
            or proxy["port"] != server["port"] or not 1 <= proxy["port"] <= 65535):
        return "excluded"
    if "tcp_fast_open" not in proxy and "streamSettings" not in out:
        return "ready_off"
    stream = out.get("streamSettings")
    if (proxy.get("tcp_fast_open") is True and stream == {"sockopt": {"tcpFastOpen": True}}
            and stream["sockopt"]["tcpFastOpen"] is True):
        return "configured_on"
    return "excluded"


def managed_summary(core, settings, pool):
    proxies, entries, outbounds = pool["proxies"], settings["residential_exits"], core["outbounds"]
    for items in (proxies, entries, outbounds):
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise ValueError("invalid inventory")
    counts = dict(pool_socks=0, inactive=0, ready_off=0, configured_on=0, excluded=0)
    for proxy in proxies:
        if proxy.get("protocol") != "socks":
            continue
        counts["pool_socks"] += 1
        deleted = proxy.get("deleted_at", 0)
        if type(deleted) is not int or deleted < 0 or type(proxy.get("enabled", True)) is not bool:
            state = "excluded"
        elif deleted or not proxy.get("enabled", True):
            state = "inactive"
        else:
            try:
                state = managed_state(proxy, proxies, entries, outbounds)
            except (KeyError, TypeError, AttributeError, ValueError):
                state = "excluded"
        counts[state] += 1
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path, nargs="?")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--tag")
    mode.add_argument("--summary", action="store_true", help="print counts only, without writing a candidate")
    mode.add_argument("--managed-summary", nargs=2, type=Path, metavar=("SETTINGS", "POOL"),
                      help="count panel-managed exits without connecting to providers")
    args = parser.parse_args()
    if (args.summary or bool(args.managed_summary)) != (args.destination is None):
        parser.error("provide a destination only with --tag")
    try:
        core = json.loads(args.source.read_text(encoding="utf-8"))
        if args.managed_summary:
            settings, pool = (json.loads(f.read_text(encoding="utf-8")) for f in args.managed_summary)
            print(json.dumps(managed_summary(core, settings, pool), sort_keys=True))
            return
        if args.summary:
            print(json.dumps(summary(core), sort_keys=True))
            return
        data = json.dumps(candidate(core, args.tag), allow_nan=False, indent=2)
    except (AttributeError, ValueError, KeyError, TypeError, OSError):
        if args.managed_summary:
            parser.error("could not read fixed proxy inventory")
        parser.error("expected a unique fixed SOCKS tag with no existing dial policy")
    try:
        with open(
            args.destination, "x", encoding="utf-8",
            opener=lambda path, flags: os.open(path, flags, 0o600),
        ) as out:
            out.write(data + "\n")
    except OSError:
        parser.error("could not create a new private candidate file")


if __name__ == "__main__":
    main()
