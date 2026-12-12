"""Seeded low-rate arrival patterns shared by the isolated runner and verifier."""
from random import Random


def schedule(seed):
    if seed not in (17, 43, 77):
        raise ValueError("unknown schedule")
    rng = Random(seed)
    kinds = {
        "pairs": [i%2 for i in range(23)],
        "sparse": [1]*9,
        "dense": [0]*31,
        "irregular": [int(rng.random() < 0.5) for _ in range(31)],
    }
    order = list(kinds)
    rng.shuffle(order)
    cursor = 0
    stages = []
    for phase in order:
        arrivals = [cursor]
        for long in kinds[phase]:
            if long:
                gap = 1.35 + rng.random()*0.35
            elif phase == "dense":
                gap = 0.26 + rng.random()*0.09
            else:
                gap = 0.32 + rng.random()*0.36
            cursor = round(cursor+gap, 6)
            arrivals.append(cursor)
        cursor = round(cursor+1.6, 6)
        stages.append((phase, cursor, arrivals))
    return stages
