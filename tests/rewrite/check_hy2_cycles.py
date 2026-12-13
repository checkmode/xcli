"""Check cycle coverage and report every paired window, even when timing is poor."""

from bisect import bisect_right
import json
from pathlib import Path
import re
import sys

from check_hy2_fair import checked_probes, pct, require
from check_hy2_recovery_pair import check_relief, times
from hy2_cycles import BLOCKS, PROBES, SCHEDULES, capacity

BITS = BLOCKS * 65536 * 8 / 1e6
ENDS = [b for _, b in SCHEDULES["cycles"]]


def timing_ok(r):
    return r["lag99_ms"] < 5 and max(p[0] for ps in r["probes"] for p in ps) < 50


def validate(rows, schedule, hashes):
    require(len(rows) == 2 * len(schedule))
    require(len(hashes) == len(set(hashes)) == 3)
    require(all(re.fullmatch("[0-9a-f]{64}", h) for h in hashes))
    for i, r in enumerate(rows):
        rep, profile = schedule[i // 2]
        bulk = (rep + int(profile == "hold")) % 2
        require((r["rep"], r["profile"], r["bulk"], r["variant"]) == (rep, profile, bulk, bulk ^ (i % 2)))
        require(r["hashes"] == hashes and r["mode"] == "both" and r["wait"] is False)
        require(len(r["marks"]) == 2 and r["marks"][1 - bulk] == [])
        m = times(r)
        require(len(m) == BLOCKS and m == sorted(m) and 0 < m[0] < 1 and 20 < m[-1] < 60)
        require(isinstance(r["relief"], list))
        check_relief(r)
        checked_probes(r, PROBES, strict_timing=False)


def matched(rows, retries):
    schedule = [(i, name) for i in range(3) for name in SCHEDULES]
    hashes = rows[0]["hashes"]
    validate(rows, schedule, hashes)
    seen = set()
    for batch in (rows, *retries):
        for r in batch:
            key = tuple(times(r))
            require(key not in seen)
            seen.add(key)
    rows = rows.copy()
    for batch in retries:
        bad = sorted({i // 2 for i, r in enumerate(rows) if not timing_ok(r)})
        require(bool(bad))
        validate(batch, [schedule[i] for i in bad], hashes)
        for j, i in enumerate(bad):
            rows[2*i:2*i+2] = batch[2*j:2*j+2]
    require(all(timing_ok(r) for r in rows))
    return rows


def blocks(r, start, end):
    m = times(r)
    return bisect_right(m, end) - bisect_right(m, start)


def summarize(group):
    latency = []
    errors = 0
    for peer in (0, 1):
        values = []
        for r in group:
            for lag, ms, n in r["probes"][r["bulk"] ^ peer]:
                if n:
                    values.append(lag + ms)
                else:
                    errors += 1
        latency.append([pct(values, p) for p in (50, 95, 99)])
    rate = capacity(SCHEDULES[group[0]["profile"]])
    changes = [event[0] for r in group for event in r["relief"]]
    return dict(
        low_blocks=sum(blocks(r, t, u) for r in group for t, u in SCHEDULES["cycles"]),
        recovery_blocks=sum(blocks(r, t, t+1) for r in group for t in ENDS),
        mbps=round(len(group) * BITS / sum(times(r)[-1] for r in group), 4),
        latency=latency, errors=errors, decisions=len(changes),
        constrained=sum(rate(t) == 16 for t in changes),
        drops=sum(r["drops"][1] for r in group),
        cpu=round(sum(sum(r["cpu"]) for r in group), 3),
        peak=round(max(r["peak"] for r in group) / 2**20, 2),
        largest_gap=max(max(b-a for a, b in zip(times(r), times(r)[1:])) for r in group),
    )


def report(rows):
    for profile in SCHEDULES:
        arms = [[r for r in rows if r["profile"] == profile and r["variant"] == v] for v in (0, 1)]
        for a, b in zip(*arms):
            changes = [event[0] for event in b["relief"]]
            print(json.dumps(dict(
                rep=a["rep"], profile=profile, timing=[timing_ok(a), timing_ok(b)],
                percent=round(100 * (times(a)[-1] / times(b)[-1] - 1), 3),
                low_delta=[blocks(b, t, u) - blocks(a, t, u) for t, u in SCHEDULES["cycles"]],
                total_delta_20s=blocks(b, 0, 20) - blocks(a, 0, 20),
                delta_blocks=[blocks(b, t, t+1) - blocks(a, t, t+1) for t in ENDS],
                growth_ms=[[round(1000*(s-t), 2) for s in changes if t <= s < t+1] for t in ENDS],
            )))
        print(profile, json.dumps([summarize(group) for group in arms]))


def main(paths):
    require(len(paths) > 0)
    files = [[json.loads(line) for line in Path(path).read_text().splitlines()] for path in paths]
    accepted = matched(files[0], files[1:])
    if len(files) > 1:
        print("original")
        report(files[0])
    print("accepted")
    report(accepted)


if __name__ == "__main__":
    main(sys.argv[1:])
