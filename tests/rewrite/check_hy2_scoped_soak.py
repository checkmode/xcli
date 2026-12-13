"""Check an uninterrupted 30-minute dual-direction HY2 run and its matched control."""

import argparse
import json
import math
from pathlib import Path
import re
from statistics import median

from check_hy2_fair import pct, require

PERIOD = 30
COUNT = 60
BITS = 12 * 2**20 * 8 / 1e6


def number(value, minimum=0):
    return type(value) in (int, float) and math.isfinite(value) and value >= minimum


def check_window(w, i):
    require(w["index"] == i)
    require(-0.11 <= w["elapsed"] - (i + 1) * PERIOD <= 0.51)
    m = w["marks"]
    require(len(m) == 192 and sorted(m) == m and all(number(t) for t in m) and 0 < m[0] < m[-1] < 30)
    require(0 < w["up"] < 20 and number(w["lag99"]))
    require(len(w["probes"]) == len(w["heartbeats"]) == 60)
    for delay, lat, size in w["probes"]:
        require(number(delay))
        if size == 0:
            require(
                lat
                in (
                    "TimeoutError",
                    "ConnectionResetError",
                    "EOFError",
                    "BrokenPipeError",
                    "ConnectionRefusedError",
                    "OSError",
                )
            )
        else:
            require(type(size) is int and 1 <= size <= 16 and number(lat) and lat > 0)
    for delay, lat in w["heartbeats"]:
        require(number(delay) and number(lat) and lat > 0)
    for field in ("cpu", "rss", "peak", "drops"):
        require(len(w[field]) == 2 and all(number(x) for x in w[field]))
    require(all(x > 0 for f in ("cpu", "peak", "rss") for x in w[f]))
    require(all(type(x) is int for x in w["drops"]))
    require(type(w["replied"]) is int and 0 <= w["replied"] <= (i + 1) * 60)


def check(data, mode):
    require(len(data) == COUNT + 2)
    head, *windows, end = data
    require(head["mode"] == end["mode"] == mode)
    require(head["windows"] == COUNT and number(head["cold"]) and head["cold"] > 0)
    require(len(set(head["hashes"])) == len(head["hashes"]) == 2)
    require(all(re.fullmatch("[0-9a-f]{64}", s) for s in head["hashes"]))
    require(number(end["elapsed"], PERIOD * COUNT) and number(end["final"]) and end["final"] > 0)
    require(len({tuple(w["marks"]) for w in windows}) == COUNT)
    replies = 0
    good = 0
    for i, w in enumerate(windows):
        check_window(w, i)
        good += sum(n > 0 for _, _, n in w["probes"])
        require(w["replied"] >= max(replies, good))
        replies = w["replied"]
    require(replies <= end["replied"] <= COUNT * 60)
    return windows


def latency(samples):
    return dict(
        ok=len(samples),
        ms=[round(v, 3) if v is not None else None for v in (pct(samples, p) for p in (50, 95, 99))],
        over500=sum(v > 500 for v in samples),
        worst=round(max(samples, default=0), 3),
    )


def stats(ws):
    def probes(a, b):
        return latency([d + t for w in ws for d, t, n in w["probes"][a:b] if n])

    def median_rate(direction):
        return round(median(BITS / (w["marks"][-1] if direction == 0 else w["up"]) for w in ws), 3)

    return dict(
        download=probes(0, 40),
        upload=probes(40, 60),
        heartbeat=latency([d + t for w in ws for d, t in w["heartbeats"]]),
        heartbeat_wire=latency([t for w in ws for _, t in w["heartbeats"]]),
        failures=sum(not n for w in ws for _, _, n in w["probes"]),
        partial=sum(0 < n < 16 for w in ws for _, _, n in w["probes"]),
        mbps=[median_rate(i) for i in (0, 1)],
        payload_mbps=[
            round(len(ws) * BITS / sum(w["marks"][-1] for w in ws), 4),
            round(len(ws) * BITS / sum(w["up"] for w in ws), 4),
        ],
        # Exploratory split observed after the run, never used to discard data.
        uploads_over_2800ms=[w["index"] for w in ws if w["up"] > 2.8],
        max_gap=round(max(b - a for w in ws for a, b in zip([0] + w["marks"], w["marks"])), 4),
        cpu=[round(sum(w["cpu"][i] for w in ws), 2) for i in (0, 1)],
        rss_peak=[round(max(w["peak"][i] for w in ws) / 2**20, 2) for i in (0, 1)],
        rss_idle=[round(median(w["rss"][i] for w in ws) / 2**20, 2) for i in (0, 1)],
        drops=[sum(w["drops"][i] for w in ws) for i in (0, 1)],
        max_lag=max(w["lag99"] for w in ws),
        max_dispatch=max(d for w in ws for d, _, _ in w["probes"]),
    )


def timing_ok(w):
    return w["lag99"] < 5 and max(d for d, _, _ in w["probes"]) < 50


def compare(stock, bounded):
    require(stock[0]["hashes"] == bounded[0]["hashes"])
    a = check(stock, "stock")
    b = check(bounded, "bounded")
    require(not {tuple(r["marks"]) for r in a}.intersection(tuple(r["marks"]) for r in b))
    paired = [i for i in range(COUNT) if timing_ok(a[i]) and timing_ok(b[i])]
    print("timing sensitivity windows", paired)
    for name, group in (("stock", a), ("bounded", b)):
        print(name, "all", json.dumps(stats(group)))
        if paired:
            print(name, "timing subset", json.dumps(stats([group[i] for i in paired])))
        for i in range(0, COUNT, 10):
            print(name, i, json.dumps(stats(group[i : i + 10])))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("stock", "bounded"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    compare(
        *[[json.loads(line) for line in f.read_text().splitlines()] for f in (args.stock, args.bounded)]
    )
