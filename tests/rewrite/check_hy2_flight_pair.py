"""Check time-aligned ACK samples and separate receiver progress from transport rates."""
import argparse
import json
import math
from pathlib import Path
import re
from statistics import median

from check_hy2_fair import checked_probes, require
from hy2_flight_pair import plan

BOUNDARIES = (3.75, 4, 4.25, 4.4)


def samples(row):
    s = row["flight"]
    require(len(s) > 50 and s[0][0] < 0 and s[-1][0] > 4.4)
    prev = None
    for value in s:
        t, sent, acked, flight, cap, rate, smooth, checks, blocked = value
        require(math.isfinite(t) and -5 < t < 60)
        require(all(type(n) is int and n >= 0 for n in value[1:]))
        require(min(rate, cap) > 0 and blocked <= checks)
        if prev:
            require(t > prev[0] and all(value[i] >= prev[i] for i in (1, 2, 7, 8)))
            require(blocked - prev[8] <= checks - prev[7])
        prev = value
    require(min(s[-1][1:3]) > 11 * 2**20)
    out = []
    for t in BOUNDARIES:
        nearest = min(s, key=lambda v: abs(v[0] - t))
        require(abs(nearest[0] - t) < 0.025)
        out.append(nearest)
    return out


def validate(rows, schedule, hashes):
    require(len(rows) == len(schedule))
    require(len(hashes) == len(set(hashes)) == 2 and all(re.fullmatch("[a-f0-9]{64}", h) for h in hashes))
    bad = set()
    for row, key in zip(rows, schedule):
        rep, profile, bulk, variant = key
        require(tuple(row[k] for k in ("rep", "profile", "bulk", "variant")) == key)
        require(row["hashes"] == hashes and row["mode"] == ("both" if variant else "off"))
        require(row["wait"] is False and len(row["marks"]) == 2 and row["marks"][1-bulk] == [])
        times = row["marks"][bulk]
        require(len(times) == 192 and times == sorted(times) and 0 < times[0] < 1 and 4.4 < times[-1] < 60)
        samples(row)
        bins = row["bins"]
        require([b[0] for b in bins] == sorted(set(b[0] for b in bins)))
        require(all(t >= 0 and n > 0 and 0 <= peak <= 105000 and lost >= 0 for t, n, peak, lost in bins))
        require(sum(b[3] for b in bins) == row["drops"][1])
        checked_probes(row, strict_timing=False)
        if row["lag99_ms"] >= 5 or any(d >= 50 for p in row["probes"] for d, _, _ in p):
            bad.add(rep)
    return bad


def match(rows, retries):
    schedule = list(plan())
    hashes = rows[0]["hashes"]
    bad = validate(rows, schedule, hashes)
    selected = rows.copy()
    all_rows = rows.copy()
    for group in retries:
        require(bad)
        required = [key for key in schedule if key[0] in bad]
        next_bad = validate(group, required, hashes)
        it = iter(group)
        selected = [next(it) if r["rep"] in bad else r for r in selected]
        all_rows.extend(group)
        bad = next_bad
    for key in ("marks", "flight"):
        require(len({str(r[key]) for r in all_rows}) == len(all_rows))
    require(not bad)
    return selected


def phases(row):
    points = samples(row)
    marks = row["marks"][row["bulk"]]
    for lo, hi, x, y in zip(BOUNDARIES, BOUNDARIES[1:], points, points[1:]):
        checks = y[7] - x[7]
        require(checks > 0)
        span = y[0] - x[0]
        group = [v for v in row["flight"] if lo <= v[0] < hi]
        require(len(group) > 0)
        bins = [v for v in row["bins"] if lo <= v[0] / 100 < hi]
        require(len(bins) > 0)
        yield [
            (y[1] - x[1]) * 8e-6 / span,
            (y[2] - x[2]) * 8e-6 / span,
            sum(lo < t <= hi for t in marks) / 16,
            median(v[5] for v in group) * 8e-6,
            median(v[6] for v in group) / 1e6,
            (y[8] - x[8]) * 100 / checks,
            max(v[2] for v in bins) / 1000,
            sum(v[3] for v in bins),
        ]


def report(rows):
    print("profile variant interval sentMbps ackMbps orderedMiB targetMbps srttMs blockedPct maxQueueMs drops")
    for profile in ("restore", "hold"):
        for variant in (0, 1):
            group = [r for r in rows if (r["profile"], r["variant"]) == (profile, variant)]
            for i, runs in enumerate(zip(*(phases(r) for r in group))):
                print(profile, variant, BOUNDARIES[i:i+2], *[round(median(v), 3) for v in zip(*runs)])
            print("per trial", [(r["marks"][r["bulk"]][-1], r["drops"][1],
                                 sum(not n for p in r["probes"] for _, _, n in p)) for r in group])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("retry", nargs="*", type=Path)
    args = parser.parse_args()
    data = list(map(json.loads, args.data.read_text().splitlines()))
    retries = [list(map(json.loads, f.read_text().splitlines())) for f in args.retry]
    selected = match(data, retries)
    for number, records in enumerate([data, *retries]):
        print("timing", number, [(r["rep"], r["profile"], r["variant"], r["lag99_ms"],
              max(d for p in r["probes"] for d, _, _ in p), sum(not n for p in r["probes"] for _, _, n in p))
              for r in records])
    print("original")
    report(data)
    if args.retry:
        print("matched")
        report(selected)
