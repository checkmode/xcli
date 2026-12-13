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


def order(rep, profile, arms=ARMS):
    i = (rep + list(PROFILES).index(profile)) % 3
    return arms[i:] + arms[:i]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ramp", action="store_true", help="use stock, Reserve, sustained in that order")
    for name in ("stock", "baseline", "candidate"):
        parser.add_argument(name, type=Path)
    parser.add_argument("rep", type=int, choices=range(3))
    parser.add_argument("profiles", nargs="+", choices=PROFILES)
    args = parser.parse_args()
    arms = RAMP if args.ramp else ARMS
    binaries = dict(zip(arms, (p.resolve() for p in (args.stock, args.baseline, args.candidate))))
    hashes = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in binaries.items()}
    for profile in args.profiles:
        rtt, restore, loss = PROFILES[profile]
        seed = 20261214 + args.rep
        for arm in order(args.rep, profile, arms):
            counts = []
            row = trial(binaries["stock"], binaries[arm], "off" if arm == "stock" else "both",
                        False, restore=restore, rtt=rtt, loss=loss, seed=seed,
                        trace=lambda log, origin: counts.append(log.count("XCLI trial sustained step")))
            if args.ramp:
                row["sustained_steps"], = counts
            print(json.dumps(dict(arm=arm, hashes=hashes, rep=args.rep, profile=profile,
                                  rtt=rtt, restore=restore, loss=loss, seed=seed, **row)), flush=True)
