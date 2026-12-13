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


CEILINGS = ("reserve", "ceiling", "flight-ceiling")


def plan(rep, arms=ARMS):
    for i, name in enumerate(SCENARIOS):
        start = (rep + i) % len(arms)
        for arm in arms[start:] + arms[:start]:
            yield name, arm


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("rep", type=int, choices=range(3))
    parser.add_argument("--ceilings", action="store_true")
    args = parser.parse_args()
    arms = CEILINGS if args.ceilings else ARMS
    paths = {k: args.root.resolve() / k for k in set(arms) | {"stock"}}
    hashes = {k: hashlib.sha256(v.read_bytes()).hexdigest() for k,v in paths.items()}
    for name, arm in plan(args.rep, arms):
        rtt, loss = SCENARIOS[name]
        seed = 20261214 + args.rep
        row = trial(paths["stock"], paths[arm], "off" if arm == "stock" else "both",
                    False, single=True, rtt=rtt, loss=loss, seed=seed)
        print(json.dumps(dict(rep=args.rep, arm=arm, profile=name, rtt=rtt, loss=loss,
                              seed=seed, hashes=hashes, **row)), flush=True)
