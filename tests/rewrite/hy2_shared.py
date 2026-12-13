"""Two synthetic HY2 identities on one listener and one serialized FIFO per direction."""
import argparse
import hashlib
import json
from pathlib import Path

from hy2_fair import trial

SCENARIOS = {
    "equal": ((40, 40), 0),
    "near-first": ((20, 100), 0),
    "far-first": ((100, 20), 0),
    "weak": ((20, 100), .005),
}
ARMS = ("stock", "bounded", "reserve")


REBOUND = ("stock", "ceiling", "rebound")
BASELINE = ("stock", "bounded", "ceiling")
CADENCE = ("ceiling", "half-step", "cadence")
SINGLE = {
    "far": ((100, 100), 0),
    "far-loss": ((100, 100), .005),
    "long": ((160, 160), 0),
    "steady": ((100, 100), 0),
}
CEILINGS = ("reserve", "ceiling", "flight-ceiling")


def plan(rep, arms=ARMS, scenarios=SCENARIOS):
    for i, name in enumerate(scenarios):
        start = (rep + i) % len(arms)
        for arm in arms[start:] + arms[:start]:
            yield name, arm


def comparison_args(parser, argv=None):
    variants = parser.add_mutually_exclusive_group()
    for flag, arms in (("ceilings", CEILINGS), ("cadence", CADENCE),
                       ("baseline", BASELINE), ("rebound", REBOUND)):
        variants.add_argument("--"+flag, dest="arms", action="store_const", const=arms)
    parser.add_argument("--single", action="store_true")
    args = parser.parse_args(argv)
    if args.single and args.arms in (CEILINGS, CADENCE):
        parser.error("--single alone selects cadence, or combine with --baseline or --rebound")
    arms = args.arms or (CADENCE if args.single else ARMS)
    return args, arms, SINGLE if args.single else SCENARIOS


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("rep", type=int, choices=range(3))
    parser.add_argument("--wire", action="store_true", help="50 ms downlink UDP accounting")
    args, arms, scenarios = comparison_args(parser)
    paths = {k: args.root.resolve() / k for k in set(arms) | {"stock"}}
    hashes = {k: hashlib.sha256(v.read_bytes()).hexdigest() for k,v in paths.items()}
    for name, arm in plan(args.rep, arms, scenarios):
        rtt, loss = scenarios[name]
        seed = 20261214 + args.rep
        restore = 0 if name == "steady" else 4
        row = trial(paths["stock"], paths[arm], "off" if arm == "stock" else "both",
                    False, single=True, rtt=rtt, loss=loss, seed=seed,
                    bulk=0 if args.single else None, restore=restore,
                    active_only=args.single, wire=args.wire)
        if arms in (CADENCE, BASELINE, REBOUND):
            row.update(restore=restore, clients=1 if args.single else 2)
        print(json.dumps(dict(rep=args.rep, arm=arm, profile=name, rtt=rtt, loss=loss,
                              seed=seed, hashes=hashes, **row)), flush=True)
