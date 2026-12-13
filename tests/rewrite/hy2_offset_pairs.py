"""Fresh process pairs with staggered HY2 upload timing, synthetic loopback only."""

import argparse
import random
from pathlib import Path


def plan(seed):
    rng = random.Random(seed)
    buckets = [list(range(i, i + 3)) for i in (7, 10, 13)]
    for bucket in buckets:
        rng.shuffle(bucket)
    groups = []
    for i in range(3):
        offsets = [bucket[i] for bucket in buckets]
        rng.shuffle(offsets)
        groups.append([(offset, ("stock", "bounded") if (i + j) % 2 == 0 else ("bounded", "stock"))
                       for j, offset in enumerate(offsets)])
    return groups


if __name__ == "__main__":
    from hy2_scoped_soak import run

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", type=Path)
    parser.add_argument("server", type=Path)
    parser.add_argument("seed", type=int)
    parser.add_argument("group", type=int, choices=range(3))
    args = parser.parse_args()
    for offset, modes in plan(args.seed)[args.group]:
        for mode in modes:
            run(args.client.resolve(), args.server.resolve(), mode, 1, offset)
