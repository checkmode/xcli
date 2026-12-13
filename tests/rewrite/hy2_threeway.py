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
GATE = ("reserve", "limited", "gate")


def add_modes(parser, *, runner=False):
    mode = parser.add_mutually_exclusive_group()
    extra = dict(type=Path) if runner else dict(action="store_true")
    mode.add_argument("--gate", help="compare Reserve, limited, gate", **extra)
    mode.add_argument("--limited", help="compare Reserve, sustained, limited", **extra)
    mode.add_argument("--ramp", action="store_true", help="compare stock, Reserve, sustained")


def policies(args):
    if args.gate:
        return GATE
    if args.limited:
        return LIMITED
    return RAMP if args.ramp else ARMS



def order(rep, profile, arms=ARMS):
    i = (rep + list(PROFILES).index(profile)) % 3
    return arms[i:] + arms[:i]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_modes(parser, runner=True)
    for name in ("stock", "baseline", "candidate"):
        parser.add_argument(name, type=Path)
    parser.add_argument("rep", type=int, choices=range(3))
    parser.add_argument("profiles", nargs="+", choices=PROFILES)
    args = parser.parse_args()
    arms = policies(args)
    paths = [args.stock, args.baseline, args.candidate]
    if "stock" not in arms:
        paths.append(args.gate or args.limited)
    keys = arms if "stock" in arms else ("stock", *arms)
    binaries = dict(zip(keys, (p.resolve() for p in paths)))
    hashes = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in binaries.items()}
    for profile in args.profiles:
        rtt, restore, loss = PROFILES[profile]
        seed = 20261214 + args.rep
        for arm in order(args.rep, profile, arms):
            counts = {}

            def record(log, origin):
                for name in arms:
                    if name in ("sustained", "limited", "gate"):
                        counts[name + "_steps"] = log.count(f"XCLI trial {name} step")
                if arms == GATE:
                    counts["refused"] = log.count("XCLI trial gate refused")

            row = trial(binaries["stock"], binaries[arm], "off" if arm == "stock" else "both",
                        False, restore=restore, rtt=rtt, loss=loss, seed=seed, trace=record)
            row.update(counts)
            print(json.dumps(dict(arm=arm, hashes=hashes, rep=args.rep, profile=profile,
                                  rtt=rtt, restore=restore, loss=loss, seed=seed, **row)), flush=True)
