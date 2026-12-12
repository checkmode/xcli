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


def group_schedule(seed):
    """Up to four arrivals/s, including idle gaps and sub-100 ms bursts."""
    if seed not in (17, 43, 77):
        raise ValueError("unknown arrival seed")
    rng = Random(seed)
    cursor = 0.0
    phases = []
    for name, count in (("idle", 8), ("busy", 12), ("variable", 16), ("resume", 12)):
        offsets = []
        for _ in range(count):
            if name == "idle":
                group = [0]*4
                wait = rng.uniform(1.55, 1.85)
            elif name in ("busy", "resume"):
                group = [0, 0, 0.33, 0.66]
                wait = 1.0
            else:
                group = [0]*rng.choice([1, 2, 3, 4])
                wait = rng.uniform(max(0.4, len(group)/4), 1.85)
            offsets.extend(round(cursor+offset, 6) for offset in group)
            cursor += wait
        cursor = round(max(cursor, offsets[-1]+1.65), 6)
        phases.append((name, cursor, offsets))
    return phases
