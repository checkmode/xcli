"""Matched runs across early, late, absent and unnecessary HY2 recovery."""

from pathlib import Path
import argparse
import hashlib
import json

from hy2_fair import trial

RESTORE = {"early": 2.5, "late": 4, "hold": 60, "steady": 0}


def plan():
    for rep in range(3):
        for index, profile in enumerate(RESTORE):
            bulk = (rep + index) % 2
            for variant in (bulk, 1 - bulk):
                yield profile, bulk, variant


def counts(log):
    steps = log.count("XCLI trial recall step") + log.count("XCLI trial headroom step")
    steps += log.count("XCLI trial short ACK step")
    steps += log.count("XCLI trial sustained step")
    steps += log.count("XCLI trial limited step")
    return steps, log.count("XCLI trial headroom commit")


def decisions(log, origin):
    events = []
    for line in log.splitlines():
        if line.startswith("LAB_RELIEF "):
            stamp, base, delay, queued, delivered, old, step, bump = map(int, line.split()[1:])
            events.append([round(stamp / 1e9 - origin, 6), base, delay, queued, delivered, old, step, bump])
    return events


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for binary in ("stock", "baseline", "candidate"):
        parser.add_argument(binary, type=Path)
    parser.add_argument("--pair", type=int, choices=range(1, 13), action="append")
    args = parser.parse_args()
    servers = [args.baseline.resolve(), args.candidate.resolve()]
    client = args.stock.resolve()
    hashes = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (client, *servers)]
    for index, (profile, bulk, variant) in enumerate(plan()):
        if args.pair and index // 2 + 1 not in args.pair:
            continue
        trace = []
        row = trial(
            client,
            servers[variant],
            "both",
            False,
            bulk=bulk,
            restore=RESTORE[profile],
            trace=lambda log, origin: trace.append((*counts(log), decisions(log, origin))),
        )
        steps, commits, relief = trace[0]
        print(json.dumps(dict(hashes=hashes, profile=profile, bulk=bulk, variant=variant,
                              steps=steps, commits=commits, relief=relief, **row)), flush=True)
