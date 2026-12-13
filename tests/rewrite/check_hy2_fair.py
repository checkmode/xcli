"""Check the full trial order and retain failed echoes in summaries."""

import argparse
import json
import math
import re
from pathlib import Path
import statistics

ORDER = "off both 0 1 1 0 both off off both 0 1".split()


def require(condition):
    if not condition:
        raise ValueError("invalid dual-listener evidence")


def pct(values, percent):
    return sorted(values)[math.ceil(len(values) * percent / 100) - 1] if values else None


def checked_probes(row, count=40, strict_timing=True, *, clients=2):
    require(clients in (1, 2))
    require(sum(row["lost"]) == row["drops"][1] and row["drops"][0] == 0)
    require(len(row["down"]) == len(row["lost"]) == 2)
    require(all(0 <= x < y for x, y in zip(row["lost"][:clients], row["down"][:clients])))
    if clients == 1:
        require(row["lost"][1] == row["down"][1] == 0)
    require(len(row["cpu"]) == clients + 1 and min(row["cpu"]) > 0 and row["peak"] > 0)
    require(0 <= row["lag99_ms"] < (5 if strict_timing else math.inf))
    require(len(row["probes"]) == len(row["missing"]) == clients)
    for missing, peer in zip(row["missing"], row["probes"]):
        require(all(0 <= n < count and isinstance(peer[n][1], str) for n in missing))
    results = []
    for series in row["probes"]:
        require(len(series) == count)
        ok = []
        failures = {}
        for delay, result, size in series:
            require(size == 0 if isinstance(result, str) else 1 <= size <= 16)
            require(0 <= delay < (50 if strict_timing else math.inf))
            if isinstance(result, str):
                require(
                    result in ("EOFError", "TimeoutError", "ConnectionResetError", "BrokenPipeError")
                )
                failures[result] = failures.get(result, 0) + 1
            else:
                require(0 < result < 6000)
                ok.append(delay + result)
        results.append(dict(p95=pct(ok, 95), errors=failures, ok=ok))
    return results


def measure(row, *, strict_timing=True):
    require(row["mode"] in ORDER)
    a, b = row["marks"]
    require(len(a) == len(b) == 192)
    for series in (a, b):
        require(sorted(series) == series and 0 < series[0] < series[-1] < 60)
    results = checked_probes(row, strict_timing=strict_timing)
    # Stop accounting at the earlier completion or 5s so neither side gets solo time.
    stop = min(5, a[-1], b[-1])
    chunks = [sum(t <= stop for t in marks) for marks in [a, b]]
    require(sum(chunks) > 0)
    jain = sum(chunks) ** 2 / (2 * sum(x * x for x in chunks))
    return dict(
        jain=jain,
        share=chunks[0] / sum(chunks),
        results=results,
        rate=192 * 65536 * 16 / 1e6 / max(a[-1], b[-1]),
        cpu=sum(row["cpu"]),
        rss=row["peak"] / 2**20,
        drops=row["drops"][1],
        stall=max(max(y - x for x, y in zip([0] + m, m)) for m in [a, b]),
    )


def comparison(rows):
    require(len(rows) == 2 * len(ORDER))
    baseline, variant = (row["identity"] for row in rows[:2])
    require(baseline["candidate"] != variant["candidate"] and baseline["stock"] == variant["stock"])
    require(len({str(r["marks"]) for r in rows}) == len(rows))
    for i, mode in enumerate(ORDER):
        a, b = rows[i * 2 : i * 2 + 2]
        require(a["mode"] == b["mode"] == mode)
        require(
            [a["identity"], b["identity"]] == ([variant, baseline] if i % 2 else [baseline, variant])
        )
    for row in rows:
        require(row["wait"] is rows[0]["wait"])
    for identity in (baseline, variant):
        print(identity)
        summarize([r for r in rows if r["identity"] == identity])


def paired(rows):
    require(len(rows) == 2 * len(ORDER))
    for i, mode in enumerate(ORDER):
        a, b = rows[i * 2 : i * 2 + 2]
        require(a["mode"] == b["mode"] == mode)
        require(a["wait"] is bool(i % 2) and b["wait"] is not a["wait"])
    require(len({str(r["marks"]) for r in rows}) == len(rows))
    require(all(r["identity"] == rows[0]["identity"] for r in rows))
    for wait in (False, True):
        group = [r for r in rows if r["wait"] is wait]
        print("wait", wait, "missing at exit", sum(len(m) for r in group for m in r["missing"]))
        summarize(group)


def summarize(rows):
    require([r["mode"] for r in rows] == ORDER)
    require(all(r["identity"] == rows[0]["identity"] for r in rows))
    identity = rows[0]["identity"]
    require(identity["stock"] != identity["candidate"])
    require(all(re.fullmatch("[a-f0-9]{64}", identity[k]) for k in ("stock", "candidate")))
    require(len({str(r["marks"]) for r in rows}) == len(rows))
    for mode in ("off", "both", "0", "1"):
        group = [measure(r) for r in rows if r["mode"] == mode]
        result = {
            k: round(statistics.median(r[k] for r in group), 3)
            for k in ("rate", "cpu", "rss", "drops", "stall", "jain", "share")
        }
        all_ok = [t for r in group for peer in r["results"] for t in peer["ok"]]
        result["pooled_ms"] = [pct(all_ok, p) for p in (50, 95, 99)]
        result["over500"] = sum(t > 500 for t in all_ok)
        result["failure_count"] = 240 - len(all_ok)
        for i in (0, 1):
            samples = [t for r in group for t in r["results"][i]["ok"]]
            result[str(i)] = dict(
                count=len(samples),
                failed=120 - len(samples),
                ms=[pct(samples, p) for p in (50, 95, 99)],
            )
        result["partial"] = sum(
            0 < size < 16 for r in rows if r["mode"] == mode for p in r["probes"] for _, _, size in p
        )
        print(mode, json.dumps(result))
        print("user 0 shares", *[round(r["share"], 3) for r in group])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    order = parser.add_mutually_exclusive_group()
    order.add_argument("--paired", action="store_true")
    order.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    (comparison if args.compare else paired if args.paired else summarize)(
        [json.loads(line) for line in args.data.read_text().splitlines()]
    )
