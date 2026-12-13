"""Validate downstream queue accounting and locate drops around each capacity cut."""

import argparse
import json
from pathlib import Path
from statistics import median
from check_hy2_recovery_pair import check, summary

from check_hy2_cycles import matched, report, require, times, SCHEDULES, BLOCKS


def queue(row):
    bins = row["bins"]
    last = -1
    total = lost = 0
    for k, size, peak, drops in bins:
        require(all(type(n) is int for n in (k, size, peak, drops)))
        require(k > last and size >= 29 and 0 <= peak <= 105000)
        require(0 <= drops <= size // 29 and (peak or drops))
        last = k
        total += size
        lost += drops
    require(total >= BLOCKS * 65536 and lost == row["drops"][1])
    require(bins[0][0] < 100 and last >= int((times(row)[-1] - 0.5) * 100))
    cuts = []
    for start, _ in SCHEDULES[row["profile"]]:
        series = [(k - 100*start, n, q, d) for k, n, q, d in bins if 0 <= k - 100*start < 50]
        require(series)
        high = [i for i, _, q, _ in series if q >= 80000]
        cuts.append(dict(
            start=start,
            first60_mbps=round(sum(n for i, n, _, _ in series if i < 6) * 8 / 60000, 3),
            peak_ms=max(q for _, _, q, _ in series) / 1000,
            high_bins=len(high),
            first_high_ms=10 * high[0] if high else None,
            drops=sum(d for _, _, _, d in series),
        ))
    return dict(rep=row["rep"], variant=row["variant"], profile=row["profile"], cuts=cuts,
                loss_bins=[[10*k, d] for k, _, _, d in bins if d])


def table(rows):
    records = [queue(row) for row in rows]
    for record in records:
        print(json.dumps(record))
    for profile in SCHEDULES:
        for arm in (0, 1):
            cuts = [c for r in records if r["variant"] == arm and r["profile"] == profile for c in r["cuts"]]
            print(profile, arm, json.dumps(dict(
                peak_median=median(c["peak_ms"] for c in cuts),
                peak_max=max(c["peak_ms"] for c in cuts),
                offered_median=median(c["first60_mbps"] for c in cuts),
                high_bins=sum(c["high_bins"] for c in cuts),
                drops_near_cut=sum(c["drops"] for c in cuts),
            )))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--steady", type=Path)
    args = parser.parse_args()
    files = [[json.loads(line) for line in path.read_text().splitlines()] for path in args.runs]
    rows = matched(files[0], files[1:])
    if len(files) > 1:
        print("original")
        report(files[0])
        table(files[0])
    print("accepted")
    report(rows)
    table(rows)
    if args.steady:
        steady = list(map(json.loads, args.steady.read_text().splitlines()))
        check(steady, steady_only=True)
        require(steady[0]["hashes"] == rows[0]["hashes"])
        for v in (0, 1):
            print("steady", v, json.dumps(summary([r for r in steady if r["variant"] == v])))
