"""Validate the rotated trial matrix before pooling successful scheduled probes."""
import json
import random
import re
import sys

from check_hy2_fair import measure, pct, require
from hy2_threeway import ARMS, PROFILES, order


def validate(rows):
    require(len(rows) == 3 * len(PROFILES) * len(ARMS))
    hashes = rows[0]["hashes"]
    require(set(hashes) == set(ARMS) and len(set(hashes.values())) == 3)
    require(all(re.fullmatch("[0-9a-f]{64}", h) for h in hashes.values()))
    seen = set()
    groups = {(p, a): [] for p in PROFILES for a in ARMS}
    schedule = ((i, p, a) for i in range(3) for p in PROFILES for a in order(i, p))
    for row, (rep, profile, arm) in zip(rows, schedule):
        require((row["rep"], row["profile"], row["arm"]) == (rep, profile, arm))
        require(row["hashes"] == hashes and row["wait"] is False)
        require(row["mode"] == ("off" if arm == "stock" else "both"))
        require((row["rtt"], row["restore"], row["loss"]) == PROFILES[profile])
        require(row["seed"] == 20261214 + rep)
        if row["loss"]:
            require(len(row["admitted"]) == len(row["injected"]) == 2)
            require(row["admitted"][1] + row["drops"][1] <= sum(row["down"]))
            for d, n in enumerate(row["admitted"]):
                require(0 < n < 1000000)
                rng = random.Random(2 * row["seed"] + d)
                require(row["injected"][d] == sum(rng.random() < row["loss"] for _ in range(n)))
        else:
            require("injected" not in row and "admitted" not in row)
        m = measure(row)
        key = tuple(sorted(map(tuple, row["marks"])))
        require(key not in seen)
        seen.add(key)
        groups[profile, arm].append(m)
    return groups


def report(groups):
    print("profile arm ok p50 p95 p99 Mbps maxGapS minShare minJain drops cpuSec peakMiB perRunP95")
    for (profile, arm), runs in groups.items():
        probes = [[v for r in m["results"] for v in r["ok"]] for m in runs]
        times = sum(probes, [])
        vals = [pct(times, p) for p in (50, 95, 99)]
        vals.extend([len(runs) / sum(1 / m["rate"] for m in runs), max(m["stall"] for m in runs),
                     min(min(m["share"], 1 - m["share"]) for m in runs), min(m["jain"] for m in runs),
                     sum(m["drops"] for m in runs), sum(m["cpu"] for m in runs), max(m["rss"] for m in runs)])
        vals.extend(pct(t, 95) for t in probes)
        print(profile, arm, len(times), *("NA" if v is None else round(v, 3) for v in vals))


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        report(validate(list(map(json.loads, f))))
