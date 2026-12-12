"""Validate single-use exit reserve trials, without assuming a speedup."""
import argparse
import json
import math
from pathlib import Path

from check_native import latency, resources, sample
from check_rto import check


def verify(rows, mode):
    check(mode in ("clean", "long", "cut"), "unknown reserve trial")
    order = ["cut"] if mode == "cut" else ["stock", "warm", "warm", "stock", "stock", "warm"]
    check(len(rows) == len(order), "incomplete comparison")
    results = []
    for row, arm in zip(rows, order):
        # Initial clean and fault records predate the configurable exit delay.
        check(row["reserve"] == arm and row.get("exit_rtt_ms", 20) == (40 if mode == "long" else 20)
              and row["edge_loss"] == "0%" and row["frequency"] == 4
              and row["early"] is True and row["mux"] == 1 and row["throttles"] == 0
              and 30 <= row["elapsed"] <= 35, "wrong workload or order")
        check(len(row["samples"]) == 120 and len(row["bulk"]) == 6
              and row["bytes_per_transfer"] == 1048576, "incomplete workload")
        beats = row["heartbeat_ms"]
        check(len(beats) == 30 and all(0 < t <= 1000 for t in beats), "bad heartbeat")
        for i, s in enumerate(row["samples"]):
            sample(s, i+1)
            check(s["op"] == "e", "missing echo")
        totals = dict(d=0, u=0)
        for i, s in enumerate(row["bulk"]):
            sample(s, i*20+1)
            check(s["op"] == "du"[i%2], "incorrect bulk order")
            totals[s["op"]] += s["ms"]
        counts = row["stats"]
        if arm == "stock":
            check(counts == {}, "unexpected reserve")
        else:
            check(set(counts) == {"hit", "miss", "stale", "prepared", "failed", "cut"}
                  and all(type(n) is int and n >= 0 for n in counts.values()), "bad counters")
            check(counts["hit"] + counts["miss"] == 127 and counts["miss"] > 0
                  and counts["prepared"] - counts["hit"] - counts["stale"] in (0, 1)
                  and counts["failed"] == 0, "reserve accounting")
            if arm == "cut":
                check(0 < counts["cut"] == counts["prepared"]//10
                      and counts["cut"] <= counts["stale"] < counts["miss"],
                      "missing stale fallback")
            else:
                check(counts["cut"] == 0, "unexpected injection")
        usage = resources(row["resources"], 120)
        check(0 < row["fixture_cpu"] < math.inf and row["fixture_peak_kib"] > 0, "fixture cost")
        results.append(dict(
            arm=arm, stats=counts, ms=latency([s["ms"] for s in row["samples"]]),
            first_ms=row["samples"][0]["ms"], heartbeat_ms=latency(beats),
            mbps={op: round(3*8*1048576/1000/ms, 3) for op, ms in totals.items()},
            fixture_cpu=row["fixture_cpu"], fixture_peak_kib=row["fixture_peak_kib"],
            cpu_s=usage["total_cpu_s"], peak_mib=usage["sampled_peak_mib"],
        ))
    reductions = []
    if mode != "cut":
        for i in range(0, 6, 2):
            pair = {r["arm"]: r["ms"]["p95"] for r in results[i:i+2]}
            reductions.append(round(100*(1-pair["warm"]/pair["stock"]), 2))
    return dict(mode=mode, results=results, p95_reduction_pct=reductions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("clean", "long", "cut"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(list(map(json.loads, args.path.read_text().splitlines())), args.mode),
                     indent=2))
