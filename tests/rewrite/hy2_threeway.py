"""Rotate real stock, scoped Bounded and Reserve across shared synthetic access links."""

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


def order(rep, profile):
    i = (rep + list(PROFILES).index(profile)) % 3
    return ARMS[i:] + ARMS[:i]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ARMS:
        parser.add_argument(name, type=Path)
    parser.add_argument("rep", type=int, choices=range(3))
    parser.add_argument("profiles", nargs="+", choices=PROFILES)
    args = parser.parse_args()
    binaries = {k: getattr(args, k).resolve() for k in ARMS}
    hashes = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in binaries.items()}
    for profile in args.profiles:
        rtt, restore, loss = PROFILES[profile]
        seed = 20261214 + args.rep
        for arm in order(args.rep, profile):
            row = trial(binaries["stock"], binaries[arm], "off" if arm == "stock" else "both",
                        False, restore=restore, rtt=rtt, loss=loss, seed=seed)
            print(json.dumps(dict(arm=arm, hashes=hashes, rep=args.rep, profile=profile,
                                  rtt=rtt, restore=restore, loss=loss, seed=seed, **row)), flush=True)
