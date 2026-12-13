"""Repeated capacity changes within a single continuous synthetic HY2 download."""

import argparse
import hashlib
import json
from pathlib import Path

from hy2_fair import trial
from hy2_recovery_pair import decisions

SCHEDULES = {
    "cycles": ((1, 3), (5, 8), (10, 11.5), (13, 16.5)),
    "hold": ((1, 120),),
}
BLOCKS = 1152
PROBES = 160


def capacity(schedule):
    def rate(t):
        for start, end in schedule:
            if start <= t < end:
                return 16
        return 40

    return rate


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("client", "control", "candidate"):
        parser.add_argument(name, type=Path)
    parser.add_argument("rep", type=int, choices=range(3))
    parser.add_argument("profiles", nargs="+", choices=SCHEDULES)
    args = parser.parse_args()
    client = args.client.resolve()
    servers = (args.control.resolve(), args.candidate.resolve())
    hashes = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (client, *servers)]
    payload = [i.to_bytes(4, "big") + bytes(65532) for i in range(BLOCKS)]
    for profile in args.profiles:
        bulk = (args.rep + int(profile == "hold")) % 2
        for variant in (bulk, 1 - bulk):
            events = []
            row = trial(client, servers[variant], "both", False, bulk=bulk,
                        restore=capacity(SCHEDULES[profile]), payload=payload, probe_count=PROBES,
                        trace=lambda log, origin: events.extend(decisions(log, origin)))
            print(json.dumps(dict(rep=args.rep, profile=profile, variant=variant, hashes=hashes,
                                  bulk=bulk, relief=events, **row)), flush=True)
