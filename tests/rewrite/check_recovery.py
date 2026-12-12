"""Validate two matched 30-minute active peer replacement trials."""
import argparse
import json
import math
import statistics
from pathlib import Path

from check_breaker import summarize


def latency(values):
    data = sorted(values)
    return {f"p{q}": data[math.ceil(len(data)*q/100)-1] for q in (50, 95, 99)} if data else {}


def trial(rows, arm, *, partial=False):
    if not 1 <= len(rows) <= 45 or (not partial and len(rows) != 45):
        raise ValueError("need 45 complete windows")
    first, fallback, healthy, rss = [], [], [], []
    per_fault, fallback_counts = [], []
    failures, healthy_errors, switches, fallback_errors, misses = [], 0, 0, 0, 0
    previous = {}
    last = 0
    cpu = dict(client=0, nginx=0, core=0)
    peak_fds = dict.fromkeys(cpu, 0)
    resting_fds = []
    for i, row in enumerate(rows):
        replaced = i % 3 == 0
        if (
            row["cycle"] != i or row["secondary"] != arm or row["policy"] != "passive"
            or row["replaced"] is not replaced or row["adaptive"] is not True
            or row["frequency"] != 4 or row["edge_loss"] != "0%"
            or len(row["snapshots"]) != 9
        ):
            raise ValueError(f"unmatched conditions at window {i}")
        stat = summarize(row, continued=i > 0)
        misses += int(not stat["returned"])
        if replaced:
            first.append(stat["first_reply_ms"])
            failures.append(stat["failed"])
            delays = [s["ms"] for s in row["samples"] if not s["hy2"] and s["ok"]]
            per_fault.append(latency(delays).get("p95"))
            fallback_counts.append(len(delays))
            fallback.extend(delays)
            fallback_errors += sum(not s["ok"] and not s["hy2"] for s in row["samples"])
        else:
            healthy_errors += stat["failed"]
            switches += stat["ws"]
            healthy.extend(s["ms"] for s in row["samples"] if s["ok"])
        snapshots = row["snapshots"]
        for j, sample in enumerate(snapshots):
            now = sample["elapsed"]
            processes = sample["processes"]
            if not (0 < now-last <= (4 if j == 0 else 5.5)) or set(processes) != set(cpu):
                raise ValueError("missing sampling interval or process")
            last = now
            for name, record in processes.items():
                value = record["cpu"]
                if not 0 <= value < math.inf or any(
                    type(record[k]) is not int or record[k] <= 0 for k in ("rss_kib", "fds")
                ):
                    raise ValueError("invalid process counters")
                if j == 0 and replaced and name == "core":
                    previous[name] = 0
                delta = value - previous.get(name, value)
                if delta < 0:
                    raise ValueError("unexpected CPU reset")
                cpu[name] += delta
                previous[name] = value
                peak_fds[name] = max(peak_fds[name], record["fds"])
            rss.append(sum(r["rss_kib"] for r in processes.values())/1024)
        if not 39.95 <= last - snapshots[0]["elapsed"] <= 41:
            raise ValueError("incomplete observation window")
        if i % 3 == 2:
            resting_fds.append(processes["client"]["fds"])
    if last < 40 * len(rows):
        raise ValueError("short trial")
    return dict(
        fallback_p95_by_fault=per_fault, counts=fallback_counts,
        windows=len(rows), elapsed=last, first_ms=first, failures=failures,
        healthy_errors=healthy_errors, false_switches=switches, missed_returns=misses,
        fallback_errors=fallback_errors, fallback_successes=len(fallback),
        fallback_ms=latency(fallback), healthy_ms=latency(healthy),
        cpu_s={k: round(v, 3) for k, v in cpu.items()},
        peak_fds=peak_fds, resting_client_fds=resting_fds,
        peak_sampled_mib=round(max(rss), 2),
        median_mib_per_block=[round(statistics.median(rss[i:i+27]), 2)
                              for i in range(0, len(rss), 27)],
    )


def gate(a, b):
    for run in (a, b):
        if (
            run["windows"] != 45 or run["missed_returns"] or run["false_switches"]
            or run["healthy_errors"] or run["fallback_errors"] or any(
                t is None or t >= 1000 for t in run["first_ms"]
            ) or max(run["failures"]) > 1 or min(run["counts"]) < 1
        ):
            raise ValueError("recovery or healthy control regression")
    if (a["counts"] != b["counts"]
            or any(y > 0.7*x for x, y in zip(a["fallback_p95_by_fault"], b["fallback_p95_by_fault"]))
            or sum(b["failures"]) > sum(a["failures"])
            or b["fallback_ms"]["p95"] > 0.7 * a["fallback_ms"]["p95"]
            or b["healthy_ms"]["p95"] > 1.05 * a["healthy_ms"]["p95"]):
        raise ValueError("matched load, fallback gain or healthy P95 regression")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plain", type=Path)
    parser.add_argument("reuse", type=Path)
    parser.add_argument("--gate", action="store_true")
    args = parser.parse_args()
    try:
        result = {arm: trial([json.loads(line) for line in path.read_text().splitlines()], arm)
                  for arm, path in (("plain", args.plain), ("reuse", args.reuse))}
        print(json.dumps(result, indent=2))
        if args.gate:
            gate(result["plain"], result["reuse"])
    except (KeyError, ValueError, TypeError, OSError) as e:
        parser.error(str(e))
