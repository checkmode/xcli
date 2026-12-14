#!/usr/bin/env python3
"""Offline conversion of a unified HY2 listener. Never installs or reloads."""
import argparse
import json
import os
from pathlib import Path


def require(ok):
    if not ok:
        raise ValueError("unexpected listener configuration")


def unique(items):
    obj = dict(items)
    require(len(items) == len(obj))
    return obj


def plan(settings_bytes, core_bytes, rollback=False):
    settings, core = (json.loads(b, object_pairs_hook=unique) for b in (settings_bytes, core_bytes))
    require(isinstance(settings, dict) and isinstance(core, dict))
    port = settings.get("hysteria2_port")
    rate = settings.get("hysteria2_brutal_mbps")
    require(type(port) is int and 1 <= port <= 65535)
    require(type(rate) is int and 1 <= rate <= 1000)
    secondary = settings.get("hysteria2_brutal_port")
    require(type(secondary) is int and secondary == 0)
    require(settings.get("hysteria2_primary_brutal") is (not rollback))
    if rollback:
        require(settings.pop("hysteria2_primary_bbr", None) is True)
    else:
        require("hysteria2_primary_bbr" not in settings)
        settings["hysteria2_primary_bbr"] = True
    entries = core.get("inbounds")
    require(isinstance(entries, list))
    candidates = []
    for item in entries:
        require(isinstance(item, dict) and isinstance(item.get("streamSettings", {}), dict))
        if (item.get("tag") in ("hysteria2", "hysteria2-brutal") or item.get("protocol") == "hysteria"
                or item.get("streamSettings", {}).get("network") == "hysteria"):
            candidates.append(item)
    require(len(candidates) == 1)
    item = candidates[0]
    require(item.get("tag") == "hysteria2" and item.get("protocol") == "hysteria")
    require(type(item.get("port")) is int and item["port"] == port)
    stream = item.get("streamSettings", {})
    require(stream.get("network") == "hysteria" and stream.get("security") == "tls")
    for obj in (item.get("settings"), stream.get("hysteriaSettings")):
        require(isinstance(obj, dict) and type(obj.get("version")) is int and obj["version"] == 2)
    mask = stream.get("finalmask")
    require(isinstance(mask, dict))
    params = mask.get("quicParams")
    require(isinstance(params, dict) and set(params) == {"congestion", "brutalUp"})
    require(params["brutalUp"] == f"{rate} mbps")
    require(params["congestion"] == ("bbr" if rollback else "force-brutal"))
    params["congestion"] = "force-brutal" if rollback else "bbr"
    settings["hysteria2_primary_brutal"] = rollback
    return tuple((json.dumps(obj, allow_nan=False, indent=2) + "\n").encode()
                 for obj in (settings, core))


def write_pair(directory, pair):
    directory.mkdir(mode=0o700)
    created = []
    try:
        for name, data in zip(("settings.json", "core.json"), pair):
            path = directory / name
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            created.append(path)
            with os.fdopen(fd, "wb") as output:
                output.write(data)
    except BaseException:
        for path in created:
            path.unlink()
        directory.rmdir()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path)
    parser.add_argument("core", type=Path)
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--output", type=Path, help="new private directory, omit to check only")
    args = parser.parse_args()
    try:
        pair = plan(args.settings.read_bytes(), args.core.read_bytes(), args.rollback)
        if args.output:
            write_pair(args.output, pair)
    except (ValueError, OSError, RecursionError):
        parser.error("check input JSON, listener mode, rate, ports and output directory")
    print("Offline candidates written." if args.output else "Compatible configuration. No files written.")


if __name__ == "__main__":
    main()
