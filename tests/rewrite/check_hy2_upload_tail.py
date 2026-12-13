"""Paired upload tail sensitivity on a full, verified 100 ms session."""
import argparse
import json
from pathlib import Path
import random

from check_hy2_rebound_soak import MODES, serial
from check_hy2_scoped_soak import check, latency, pct, require, timing_ok


def collect(a, b, *, count=60, offset=10):
    require(a[0]["hashes"] == b[0]["hashes"])
    for data in (a,b):
        require(data[0]["rtt_ms"] == 100 and data[0]["upload_offset"] == offset)
    groups = [check(data, mode, count) for data, mode in zip((a,b), MODES)]
    for key in ("marks", "sent", "received"):
        require(len({tuple(w[key]) for group in groups for w in group}) == 2*count)
    records = []
    for index, windows in enumerate(zip(*groups, strict=True)):
        # Upstream drop totals cover the whole 30 s cycle, not individual requests.
        drops = [w["drops"][0] for w in windows]
        stop = min(w["up"] for w in windows)
        probes = []
        received = []
        for n in range(20):
            values = [w["probes"][40+n] for w in windows]
            if any(n*.25 + d/1000 >= stop for d, _, _ in values):
                break
            # Do not silently remove a failure from either tail.
            require(all(size > 0 for _, _, size in values))
            probes.append(tuple(d+ms for d, ms, _ in values))
            received.append(tuple(sum(t <= n*.25 + d/1000 for t in w["received"][1:])
                                  for w,(d,_,_) in zip(windows,values)))
        require(probes)
        records.append(dict(index=index, drops=drops, received=received, timing=all(map(timing_ok, windows)), probes=probes))
    return records


def describe(rows):
    samples = [v for row in rows for v in row["probes"]]
    if not samples:
        return None
    return [dict(**latency(values), above150=sum(v>150 for v in values),
                 above200=sum(v>200 for v in values)) for values in zip(*samples)]


def delta(rows):
    left,right = zip(*(v for r in rows for v in r["probes"]))
    return round(pct(right,95)-pct(left,95),3)


def resample(rows, length, draws=2000):
    # Resample the same contiguous runs on both arms. Wrap at session end.
    require(len(rows) % length == 0)
    rng = random.Random(20261214+length)
    diffs = []
    for _ in range(draws):
        starts = [rng.randrange(len(rows)) for _ in range(len(rows)//length)]
        diffs.append(delta([rows[(start+j)%len(rows)] for start in starts for j in range(length)]))
    return [pct(diffs,q) for q in (2.5,50,97.5)]


def progress(rows):
    # Use actual application block completion at the remote fixture, without
    # assuming a later packet observation or retransmit caused the latency.
    bins = {}
    for start in (0, 48, 96, 144, 192):
        bins[start] = []
        for side in (0,1):
            values = [lat[side] for r in rows for lat, n in zip(r["probes"],r["received"],strict=True)
                      if start <= n[side] < start+48]
            bins[start].append(dict(**latency(values), above150=sum(v>150 for v in values)))
    return bins


def replicate(reference, runs):
    require(len(runs)==6)
    for key in ("marks", "received", "sent"):
        require(len({tuple(w[key]) for r in runs for w in r[1:-1]}) == 24)
    out = {}
    combined = []
    for i, offset in enumerate((8,10,12)):
        a,b = runs[2*i:2*i+2]
        require(a[0]["hashes"] == reference)
        rows = collect(a,b,count=4,offset=offset)
        combined.extend(rows)
        out[offset] = dict(all=describe(rows), timing=[r["timing"] for r in rows],
                           drops=[r["drops"] for r in rows], progress=progress(rows),
                           by_cycle=[describe([r]) for r in rows])
    out["combined"] = dict(all=describe(combined), progress=progress(combined),
                           first=describe([r for r in combined if r["index"] == 0]),
                           later=describe([r for r in combined if r["index"] > 0]),
                           early_slow=[[r["index"], *[sum(p[j] > 150 for p in r["probes"][3:6])
                                                       for j in range(2)]] for r in combined],
                           positions=[describe([dict(probes=r["probes"][i:i+1])
                                                for r in combined]) for i in range(11)])
    return out


def summarize(rows):
    require([r["index"] for r in rows] == list(range(60)))
    dropped = [r for r in rows if any(r["drops"])]
    clean = [r for r in rows if not any(r["drops"])]
    slots = {}
    for i in range(max(len(r["probes"]) for r in rows)):
        slots[i] = describe([dict(probes=r["probes"][i:i+1]) for r in rows])
    return dict(all=describe(rows), progress=progress(rows), timing=describe([r for r in rows if r["timing"]]),
                dropped=[[r["index"],*r["drops"]] for r in dropped],
                with_drops=describe(dropped), without_drops=describe(clean), slots=slots,
                blocks=[delta(rows[i:i+10]) for i in range(0,60,10)],
                omit_one=[delta(rows[:i]+rows[i+1:]) for i in range(60)],
                resampled={n:resample(rows,n) for n in (1,5,10)})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stock", type=Path)
    p.add_argument("bounded", type=Path)
    p.add_argument("--replicate", nargs=6, type=Path)
    args = p.parse_args()
    a,b = serial(args.stock), serial(args.bounded)
    result = summarize(collect(a,b))
    if args.replicate:
        result["repeat"] = replicate(a[0]["hashes"],list(map(serial,args.replicate)))
    print(json.dumps(result, indent=2))
