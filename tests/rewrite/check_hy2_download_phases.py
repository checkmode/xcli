"""In-order download progress and post-restoration time in the 40/16/40 soak."""

import argparse
from bisect import bisect_right
import json
from pathlib import Path
from statistics import mean

from check_hy2_scoped_soak import BITS, check, pct, require, timing_ok


def progress(w):
    # Count only complete 64 KiB chunks. Reassembly can release several at once.
    marks = w["marks"]
    require(len(marks) == 192 and marks == sorted(marks) and 0 < marks[0] < 1)
    require(4.25 < marks[-1] < 30)
    a, b, c = [bisect_right(marks, t) for t in (1, 4, 4.25)]
    return (a, b - a, c - b, len(marks) - c)


def summarize(windows):
    chunks = list(zip(*(progress(w) for w in windows)))
    duration = [w["marks"][-1] for w in windows]
    tail_ms = [1000 * (t - 4) for t in duration]
    return dict(
        n=len(windows),
        mean_mib=[round(mean(part) / 16, 4) for part in chunks],
        restore_mib_p5_p50_p95=[
            pct([a + b for a, b in zip(*chunks[:2])], p) / 16 for p in (5, 50, 95)
        ],
        tail_ms_p50_p95_p99=[round(pct(tail_ms, p), 3) for p in (50, 95, 99)],
        mean_tail_ms=round(mean(tail_ms), 3),
        mbps=round(BITS / mean(duration), 4),
        failures=sum(not n for w in windows for _, _, n in w["probes"]),
    )


def compare(stock, bounded):
    require(stock[0]["hashes"] == bounded[0]["hashes"])
    require(stock[0].get("upload_offset", 10) == bounded[0].get("upload_offset", 10) == 10)
    a, b = check(stock, "stock"), check(bounded, "bounded")
    require(not {tuple(w["marks"]) for w in a}.intersection(tuple(w["marks"]) for w in b))
    valid = [i for i, (x, y) in enumerate(zip(a, b)) if timing_ok(x) and timing_ok(y)]
    result = {"stock": summarize(a), "bounded": summarize(b), "matched_timing": valid}
    if valid:
        for name, group in (("stock", a), ("bounded", b)):
            result[name + "_timing"] = summarize([group[i] for i in valid])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("bounded", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(*(list(map(json.loads, p.read_text().splitlines()))
                               for p in (args.stock, args.bounded))), indent=2))
