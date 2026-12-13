"""Validate the rotated trial matrix before pooling successful scheduled probes."""
import json
import random
import re
import argparse
from pathlib import Path

from check_hy2_fair import measure, pct, require
from hy2_threeway import ARMS, LIMITED, PROFILES, RAMP, order


def validate(rows, arms=ARMS, *, strict_timing=True):
    require(len(rows) == 3 * len(PROFILES) * len(arms))
    hashes = rows[0]["hashes"]
    keys = set(arms) | {"stock"}
    require(set(hashes) == keys and len(set(hashes.values())) == len(keys))
    require(all(re.fullmatch("[0-9a-f]{64}", h) for h in hashes.values()))
    seen = set()
    groups = {(p, a): [] for p in PROFILES for a in arms}
    schedule = ((i, p, a) for i in range(3) for p in PROFILES for a in order(i, p, arms))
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
        m = measure(row, strict_timing=strict_timing)
        if arms in (RAMP, LIMITED):
            n = row.get("sustained_steps")
            require(type(n) is int and n >= 0 and (n == 0 or arm == "sustained"))
            m["steps"] = n
            if arms == LIMITED:
                limited = row.get("limited_steps")
                require(type(limited) is int and limited >= 0 and (limited == 0 or arm == "limited"))
                m["steps"] += limited
        key = tuple(sorted(map(tuple, row["marks"])))
        require(key not in seen)
        seen.add(key)
        groups[profile, arm].append(m)
    return groups


def bad_groups(rows):
    return {(r["rep"], r["profile"]) for r in rows
            if r["lag99_ms"] >= 5 or any(d >= 50 for p in r["probes"] for d, _, _ in p)}


def matched(rows, replacements, arms=ARMS):
    validate(rows, arms, strict_timing=False)
    seen = {tuple(sorted(map(tuple, r["marks"]))) for r in rows}
    rows = rows.copy()
    for group in replacements:
        bad = bad_groups(rows)
        positions = [i for i, row in enumerate(rows) if (row["rep"], row["profile"]) in bad]
        require(positions and len(group) == len(positions))
        for i, row in zip(positions, group):
            marks = tuple(sorted(map(tuple, row["marks"])))
            require(marks not in seen and row["hashes"] == rows[i]["hashes"])
            seen.add(marks)
            rows[i] = row
        validate(rows, arms, strict_timing=False)
    return validate(rows, arms)


def report(groups):
    ramp = ("step", "sustained") in groups
    print("profile arm ok p50 p95 p99 Mbps maxGapS minShare minJain drops cpuSec peakMiB perRunP95"
          + (" steps slowestPeerP99 worstTrialUser0Share" if ramp else ""))
    for (profile, arm), runs in groups.items():
        probes = [[v for r in m["results"] for v in r["ok"]] for m in runs]
        times = sum(probes, [])
        vals = [pct(times, p) for p in (50, 95, 99)]
        vals.extend([len(runs) / sum(1 / m["rate"] for m in runs), max(m["stall"] for m in runs),
                     min(min(m["share"], 1 - m["share"]) for m in runs), min(m["jain"] for m in runs),
                     sum(m["drops"] for m in runs), sum(m["cpu"] for m in runs), max(m["rss"] for m in runs)])
        vals.extend(pct(t, 95) for t in probes)
        if ramp:
            vals.append(sum(m["steps"] for m in runs))
            vals.append(max((pct(r["ok"], 99) for m in runs for r in m["results"] if r["ok"]), default=None))
            worst = min(runs, key=lambda m: min(m["share"], 1 - m["share"]))
            vals.append(worst["share"])
        print(profile, arm, len(times), *("NA" if v is None else round(v, 3) for v in vals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--limited", action="store_true")
    mode.add_argument("--ramp", action="store_true")
    parser.add_argument("data", nargs="+", type=Path)
    args = parser.parse_args()
    rows, *retries = [list(map(json.loads, f.read_text().splitlines())) for f in args.data]
    arms = LIMITED if args.limited else RAMP if args.ramp else ARMS
    if retries:
        print("original", sorted(bad_groups(rows)))
        report(validate(rows, arms, strict_timing=False))
        print("matched")
    report(matched(rows, retries, arms))
