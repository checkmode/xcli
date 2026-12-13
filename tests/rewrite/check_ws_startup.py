"""Validate ordered cold-start measurements, including failed first attempts."""
import argparse
import json
import math
from pathlib import Path
from statistics import median


def validate(rows, rounds, probe):
    delays = (0, 30, "echo") if probe else (0, 30)
    arms = [(delay, enabled) for delay in delays for enabled in (False, True)]
    if rounds <= 0 or len(rows) != len(arms) * rounds:
        raise ValueError("incomplete series")
    groups = {arm: [] for arm in arms}
    it = iter(rows)
    for rep in range(rounds):
        for delay, enabled in (arms if rep % 2 == 0 else arms[::-1]):
            row = next(it)
            if row["rep"] != rep or row["enabled"] is not enabled or row["delay"] != delay:
                raise ValueError("unexpected trial order")
            for key in ("bind_ms", "wait_ms"):
                if not math.isfinite(row[key]) or row[key] < 0:
                    raise ValueError("invalid timing")
            if delay == "echo":
                if not 1 <= row["probes"] <= 64:
                    raise ValueError("invalid probe count")
            elif "probes" in row or row["wait_ms"] < delay:
                raise ValueError("invalid delay")
            if row["stage"] == "done":
                if ("error" in row or row["valid"] is not True or row["exit_count"] != 1
                        or row["upgrades"] != 1 or not 0 < row["small_ms"] < 6000):
                    raise ValueError("unverified success")
            elif not (row["stage"] == "small" and row["error"] in
                      ("ConnectionResetError", "IncompleteReadError") and row["valid"] is False
                      and row["exit_count"] == row["upgrades"] == 0 and "small_ms" not in row):
                raise ValueError("unclassified failure, inspect raw evidence")
            groups[delay, enabled].append(row)
    return groups


def report(groups):
    print("delay early ok total bindMedian waitMedian waitMax probesMax")
    for (delay, enabled), group in groups.items():
        print(delay, enabled, sum(r["valid"] for r in group), len(group),
              round(median(r["bind_ms"] for r in group), 3),
              round(median(r["wait_ms"] for r in group), 3),
              max(r["wait_ms"] for r in group), max(r.get("probes", 0) for r in group))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("series", type=Path)
    parser.add_argument("rounds", type=int)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    report(validate([json.loads(line) for line in args.series.read_text().splitlines()],
                    args.rounds, args.probe))
