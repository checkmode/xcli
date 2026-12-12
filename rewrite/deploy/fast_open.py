"""Generate a private candidate enabling TCP Fast Open for one fixed SOCKS exit."""
import argparse
import copy
import json
import os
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--tag", required=True)
    args = parser.parse_args()
    try:
        core = json.loads(args.source.read_text(encoding="utf-8"))
        data = json.dumps(candidate(core, args.tag), allow_nan=False, indent=2)
    except (AttributeError, ValueError, KeyError, TypeError, OSError):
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
