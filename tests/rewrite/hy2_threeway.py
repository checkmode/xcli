"""Rotate stock and two experimental HY2 policies across shared synthetic access links."""

import argparse
import hashlib
import json
from pathlib import Path

from hy2_fair import trial

PROFILES = {
    "step": (40, 4, 0),
    "far": (100, 4, 0),
    "loss": (100, 4, 0.005),
    "near": (20, 0, 0),
}
ARMS = ("stock", "bounded", "reserve")


RAMP = ("stock", "reserve", "sustained")
LIMITED = ("reserve", "sustained", "limited")


def order(rep, profile, arms=ARMS):
    i = (rep + list(PROFILES).index(profile)) % 3
    return arms[i:] + arms[:i]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--limited", type=Path, help="add limited server, use stock only as client")
    mode.add_argument("--ramp", action="store_true", help="use stock, Reserve, sustained in that order")
    for name in ("stock", "baseline", "candidate"):
        parser.add_argument(name, type=Path)
    parser.add_argument("rep", type=int, choices=range(3))
    parser.add_argument("profiles", nargs="+", choices=PROFILES)
    args = parser.parse_args()
    arms = LIMITED if args.limited else RAMP if args.ramp else ARMS
    paths = [args.stock, args.baseline, args.candidate]
    if args.limited:
        paths.append(args.limited)
    binaries = dict(zip(("stock", *arms) if args.limited else arms, (p.resolve() for p in paths)))
    hashes = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in binaries.items()}
    for profile in args.profiles:
        rtt, restore, loss = PROFILES[profile]
        seed = 20261214 + args.rep
        for arm in order(args.rep, profile, arms):
            counts = []
            row = trial(binaries["stock"], binaries[arm], "off" if arm == "stock" else "both",
                        False, restore=restore, rtt=rtt, loss=loss, seed=seed,
                        trace=lambda log, origin: counts.extend(log.count(f"XCLI trial {name} step")
                                                                for name in ("sustained", "limited")))
            if args.limited:
                row["sustained_steps"], row["limited_steps"] = counts
            elif args.ramp:
                row["sustained_steps"] = counts[0]
            print(json.dumps(dict(arm=arm, hashes=hashes, rep=args.rep, profile=profile,
                                  rtt=rtt, restore=restore, loss=loss, seed=seed, **row)), flush=True)
