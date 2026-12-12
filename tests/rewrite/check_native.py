"""Verify isolated Xray client session-budget comparisons."""
import argparse
import json
import math
import re
import statistics
from pathlib import Path

from check_recovery import latency

ORDER = (128, 1024, 1024, 128, 128, 1024)
NAMES = ("client", "core", "nginx")


def resources(records, count, *, interval=20, names=NAMES):
    if len(records) != math.ceil(count/interval)+1:
        raise ValueError("resource snapshot count")
    previous = dict.fromkeys(names, 0)
    rss = []
    for record in records:
        if set(record) != set(names):
            raise ValueError("missing process")
        for name, values in record.items():
            if not previous[name] <= values["cpu"] < math.inf or any(
                type(values[key]) is not int or values[key] <= 0 for key in ("rss_kib", "fds")
            ):
                raise ValueError("invalid resource data")
            previous[name] = values["cpu"]
        rss.append(sum(v["rss_kib"] for v in record.values()) / 1024)
    cpu = {k: round(previous[k]-records[0][k]["cpu"], 3) for k in names}
    return dict(
        cpu_s=cpu, total_cpu_s=round(sum(cpu.values()), 3),
        sampled_peak_mib=round(max(rss), 2),
        median_rss_mib=[round(statistics.median(rss[i:i+60]), 2)
                        for i in range(1, len(rss), 60)],
        peak_fds={k: max(r[k]["fds"] for r in records) for k in names},
        final_fds={k: records[-1][k]["fds"] for k in names},
    )


def sample(s, seq):
    if s["seq"] != seq or not 0 <= s["lag_ms"] <= 100 or not 0 < s["ms"] < math.inf:
        raise ValueError("bad dispatch or duration")


def trial(row, mode):
    if mode == "cut":
        if (
            row["layer"] != "websocket" or row["ws_mux"] != 1 or not row["mixed"]
            or row["early"] is not True or row["cut_bulk"] or row["carriers"] != 4
            or row["probe_carriers"] != 2 or row["survivors"] != [False, True, True, True]
            or row["interrupted"] != 1 or row["verified_new"] != 10
            or not 0 < row["first_new_ms"] <= row["fault_to_verified_ms"] < math.inf
        ):
            raise ValueError("lost isolation or missed recovery")
        return row
    count = 7200 if mode == "soak" else 390
    mixed = mode in ("mixed", "weak")
    if (row["frequency"] != 4 or row["early"] is not True or row["mux"] != 1
            or row["throttles"] != 0 or len(row["samples"]) != count
            or row["edge_loss"] != ("0.25%" if mode == "weak" else "0%")
            or not count/4 <= row["elapsed"] < count/4+2
            or ("bulk" in row) != mixed):
        raise ValueError("incorrect native workload")
    seen, changes, times = set(), [], []
    for i, item in enumerate(row["samples"], 1):
        sample(item, i)
        times.append(item["ms"])
        if mixed:
            if item["op"] != "e":
                raise ValueError("missing echo")
            continue
        live = item["carriers"]
        if not live or any(type(k) is not int or k <= 0 for k in live):
            raise ValueError("invalid socket evidence")
        for k in live:
            if k not in seen:
                if k != len(seen)+1:
                    raise ValueError("nonconsecutive socket ID")
                changes.append(i)
                seen.add(k)
    result = dict(budget=row["budget"], changes=changes, ms=latency(times),
                  p999_ms=sorted(times)[math.ceil(count*0.999)-1], max_ms=max(times),
                  over_200ms=sum(t > 200 for t in times), **resources(row["resources"], count))
    if mixed:
        beats = row["heartbeat_ms"]
        if (len(beats) != 98 or not all(0 < t <= 1000 for t in beats)
                or row["bytes_per_transfer"] != 1048576 or len(row["bulk"]) != 20):
            raise ValueError("incomplete mixed workload")
        result["heartbeat_ms"] = latency(beats)
        totals = dict(d=0, u=0)
        for i, item in enumerate(row["bulk"]):
            sample(item, 1+20*i)
            if item["op"] != "du"[i % 2]:
                raise ValueError("bulk order")
            totals[item["op"]] += item["ms"]
        result["mbps"] = {op: round(10*8*1048576/ms/1000, 3) for op, ms in totals.items()}
    return result


def aged(rows):
    if tuple(r["budget"] for r in rows) != (128, 128, 1024, 1024):
        raise ValueError("expected both cut and idle per client")
    for r in rows:
        if r["precondition"] != 180 or r["opened_at"] != list(range(1, 181, r["budget"])):
            raise ValueError("expected aged carrier")
    cuts = compare(rows[::2], "cut")
    for r in rows[1::2]:
        idle = r["idle"]
        if (
            r["digest"] != rows[0]["digest"] or len(idle) != 4
            or any(not t <= s["seconds"] <= t+1 for t, s in zip((0, 8, 18, 35), idle))
            or not idle[0]["carriers"] or idle[-1]["carriers"] or r["throttles"]
            or len(r["resume_ms"]) != 10 or not all(0 < ms < 3000 for ms in r["resume_ms"])
        ):
            raise ValueError("idle cleanup or resume failure")
    return dict(cuts=cuts, idle=rows[1::2])


def compare(rows, mode):
    if mode == "aged":
        return aged(rows)
    order = ORDER[:2] if mode in ("cut", "soak") else ORDER
    if tuple(r["budget"] for r in rows) != order or len({r["digest"] for r in rows}) != 1:
        raise ValueError("need matched client binaries in the expected order")
    if not re.fullmatch("[0-9a-f]{64}", rows[0]["digest"]):
        raise ValueError("invalid binary digest")
    stats = [trial(r, mode) for r in rows]
    return [dict(control=stats[i], candidate=stats[j])
            for i, j in ((0, 1), (3, 2), (4, 5)) if i < len(stats)]


def gate(pairs, mode):
    if mode in ("cut", "aged"):
        return
    for pair in pairs:
        a, b = pair["control"], pair["candidate"]
        if b["ms"]["p95"] > 1.05*a["ms"]["p95"]:
            raise ValueError("probe P95 regression")
        if mode in ("pairs", "soak"):
            count = 7200 if mode == "soak" else 390
            for arm in (a, b):
                if arm["changes"] != list(range(1, count+1, arm["budget"])):
                    raise ValueError("turnover differs from requested session limit")
            if b["over_200ms"] > 0.5*a["over_200ms"]:
                raise ValueError("cold events did not halve")
            if mode == "soak" and (
                b["sampled_peak_mib"] > 1.1*a["sampled_peak_mib"]
                or b["total_cpu_s"] > 1.1*a["total_cpu_s"]
                or b["peak_fds"]["client"] > a["peak_fds"]["client"]+2
            ):
                raise ValueError("soak resource regression")
    if mode in ("mixed", "weak"):
        for op in ("d", "u"):
            if statistics.median(p["candidate"]["mbps"][op]/p["control"]["mbps"][op]
                                 for p in pairs) < 0.95:
                raise ValueError("median bulk throughput regression")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("pairs", "soak", "mixed", "weak", "cut", "aged"))
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--gate", action="store_true")
    args = parser.parse_args()
    try:
        trials = [json.loads(line) for f in args.files for line in f.read_text().splitlines()]
        result = compare(trials, args.mode)
        print(json.dumps(result, indent=2))
        if args.gate:
            gate(result, args.mode)
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.error(str(exc))
