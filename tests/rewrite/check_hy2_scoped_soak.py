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


def upload_phases(w):
    sent, received = w.get("sent"), w.get("received")
    for series, length in ((sent, 194), (received, 193)):
        require(isinstance(series, list) and len(series) == length)
        require(all(number(v) for v in series) and series == sorted(series))
        require(series[-1] <= w["up"] + 0.000001)
    require(sent[0] <= received[0])
    gap, block = max((b - a, i) for i, (a, b) in enumerate(zip(received, received[1:]), 1))
    events = w.get("bbr")
    if events is not None:
        require(isinstance(events, list))
        last = -0.2
        for t, phase in events:
            require(number(t, last) and t <= w["up"] + 0.1)
            require(phase in ("PROBE_RTT", "PROBE_BW", "STARTUP", "DRAIN"))
            last = t
    return dict(
        index=w["index"],
        bbr=events,
        gap_seconds=received[block - 1:block + 1],
        ms=[round(v * 1000, 3) for v in (
            sent[0], sent[1], sent[-1], received[0], received[1], received[16],
            received[-1], w["up"] - received[-1], w["up"], gap,
        )],
        gap_block=block,
    )


def check_window(w, i):
    require(w["index"] == i)
    require(-0.11 <= w["elapsed"] - (i + 1) * PERIOD <= 0.51)
    m = w["marks"]
    require(len(m) == 192 and sorted(m) == m and all(number(t) for t in m) and 0 < m[0] < m[-1] < 30)
    require(0 < w["up"] < 20 and number(w["lag99"]))
    if "sent" in w or "received" in w:
        upload_phases(w)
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


def check(data, mode, count=COUNT):
    require(len(data) == count + 2)
    head, *windows, end = data
    require(head.get("upload_offset", 10) in range(7, 16))
    require(head.get("rtt_ms", 40) in (40, 100, 160))
    require(head.get("upstream_mbps", 40) in (20, 40, 80))
    require(head["mode"] == end["mode"] == mode)
    require(head["windows"] == count and number(head["cold"]) and head["cold"] > 0)
    require(len(set(head["hashes"])) == len(head["hashes"]) == 2)
    require(all(re.fullmatch("[0-9a-f]{64}", s) for s in head["hashes"]))
    require(number(end["elapsed"], PERIOD * count) and number(end["final"]) and end["final"] > 0)
    require(len({tuple(w["marks"]) for w in windows}) == count)
    replies = 0
    good = 0
    for i, w in enumerate(windows):
        check_window(w, i)
        good += sum(n > 0 for _, _, n in w["probes"])
        require(w["replied"] >= max(replies, good))
        replies = w["replied"]
    require(replies <= end["replied"] <= count * 60)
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


def check_pair(a, b):
    for key, default in (("rtt_ms", 40), ("upload_offset", 10), ("upstream_mbps", 40),
                         ("upstream_ms", 105), ("stream_kib", None), ("max_kib", None),
                         ("credit_mode", None), ("next_rate", None)):
        require(a.get(key, default) == b.get(key, default))
    require(a["hashes"] == b["hashes"])


def compare(stock, bounded):
    check_pair(stock[0], bounded[0])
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
    p.add_argument("--trace-windows", type=int, choices=range(1, COUNT + 1))
    args = p.parse_args()
    pair = [[json.loads(line) for line in f.read_text().splitlines()] for f in (args.stock, args.bounded)]
    if args.trace_windows:
        check_pair(pair[0][0], pair[1][0])
        seen = set()
        for mode, data in zip(("stock", "bounded"), pair):
            windows = check(data, mode, args.trace_windows)
            for w in windows:
                trace = upload_phases(w)
                key = tuple(w["received"])
                require(key not in seen)
                seen.add(key)
                print(mode, json.dumps(trace))
            print(mode, "all", json.dumps(stats(windows)))
    else:
        compare(*pair)
