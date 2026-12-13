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


def cadence_offsets(mode):
    """Absolute deadlines in ms. The 180 ms sample seeds history after initial setup."""
    start = (0, 0, 0, 0, 1500, 1565, 1690, 1820)
    if mode == "silent":
        return start + (3320, 4820, 6320, 7820, 9320, 9385, 9510, 9640, 11140, 12640, 14140, 15640)
    if mode == "broken":
        return (0, 0, 0, 180) + start[4:] + (3320, 3580, 3705, 3835, 5335, 5400, 5525, 5655, 7155, 7220, 7345, 7475)
    if mode == "rhythm":
        # Gaps 1650, 1400 and 1900 ms. Last gap exceeds the tolerance.
        return start + (3470, 3535, 3660, 3790, 5190, 5255, 5380, 5510, 7410, 7475, 7600, 7730)
    raise ValueError("unknown cadence schedule")
