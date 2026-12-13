"""Run the same instrumented HY2 binary with and without Reserve."""
import argparse
import hashlib
import json
from pathlib import Path

from hy2_fair import trial


def trace(log, origin):
    by_port = {}
    for line in log.splitlines():
        if line.startswith("LAB_FLIGHT "):
            port, ns, *fields = map(int, line.split()[1:])
            by_port.setdefault(port, []).append([round(ns / 1e9 - origin, 6), *fields])
    # Keep only the transfer connection. Never persist listener IDs.
    stream, = [s for s in by_port.values() if s[-1][1] > 1024**2]
    return stream


def plan():
    for rep in range(3):
        for profile in ("restore", "hold"):
            bulk = (rep + int(profile == "hold")) % 2
            for variant in (bulk, 1 - bulk):
                yield rep, profile, bulk, variant


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("server", type=Path)
    parser.add_argument("rep", type=int, choices=range(3))
    args = parser.parse_args()
    client, server = args.stock.resolve(), args.server.resolve()
    hashes = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (client, server)]
    for rep, profile, bulk, variant in plan():
        if rep != args.rep:
            continue
        end = 4 if profile == "restore" else 60
        flight = []
        row = trial(client, server, "both" if variant else "off", False, bulk=bulk,
                    restore=lambda t: 16 if 1 <= t < end else 40,
                    trace=lambda log, origin: flight.extend(trace(log, origin)))
        print(json.dumps(dict(rep=rep, profile=profile, bulk=bulk, variant=variant,
                              hashes=hashes, flight=flight, **row)), flush=True)
