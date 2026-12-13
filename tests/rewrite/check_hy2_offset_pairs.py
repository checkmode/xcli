"""Check randomized paired synthetic runs without dropping timing outliers."""

import argparse
from bisect import bisect_right
from itertools import product
import json
from pathlib import Path
from statistics import median

from check_hy2_fair import require, pct
from check_hy2_scoped_soak import check, stats, timing_ok, upload_phases
from hy2_offset_pairs import plan


def pairs(groups, seed):
    require(len(groups) == 3 and all(len(g) == 18 for g in groups))
    hashes = groups[0][0]["hashes"]
    seen = set()
    results = []
    for group, schedule in zip(groups, plan(seed)):
        for j, (offset, modes) in enumerate(schedule):
            arms = {}
            for k, mode in enumerate(modes):
                i = 6 * j + 3 * k
                batch = group[i:i + 3]
                head = batch[0]
                require(head["hashes"] == hashes and head["upload_offset"] == offset)
                w, = check(batch, mode, 1)
                require(w["bbr"] is None and not w["minimum"])
                upload_phases(w)
                for field in ("received", "marks"):
                    key = tuple(w[field])
                    require(key not in seen)
                    seen.add(key)
                arms[mode] = dict(w, index=offset)
            results.append((arms["stock"], arms["bounded"]))
    return sorted(results, key=lambda ab: ab[0]["index"])


def progress(w):
    # Count fully checked 64 KiB blocks. No interpolation across stalls.
    return [bisect_right(w["marks"], t) for t in (1, 2, 3, 4, 4.25, 4.5)]


def summarize(data):
    output = {}
    for label, windows in zip(("stock", "bounded"), zip(*data)):
        runs = stats(windows)
        runs["blocks"] = [median(column) for column in zip(*(progress(w) for w in windows))]
        runs["upload_ms"] = [round(pct([w["up"] * 1000 for w in windows], p), 3)
                             for p in (50, 95, 99)]
        output[label] = runs
    deltas = [round(1e6 * (b["up"] - a["up"])) for a, b in data]
    # Descriptive sensitivity to reversing paired signs, not an independence test.
    output["sum_us"] = sum(deltas)
    output["abs_sum_at_least_observed"] = sum(
        abs(sum(d * s for d, s in zip(deltas, signs))) >= abs(sum(deltas))
        for signs in product((-1, 1), repeat=len(data))
    )
    output["patterns"] = 2**len(data)
    return output


def compare(data):
    for pair in data:
        print(json.dumps(dict(
            offset=pair[0]["index"], timing=[timing_ok(w) for w in pair],
            up_ms=[round(1000 * w["up"], 3) for w in pair],
            gap_ms=[upload_phases(w)["ms"][-1] for w in pair],
            down_ms=[round(1000 * w["marks"][-1], 3) for w in pair],
            blocks=[progress(w) for w in pair],
        )))
    print("all", json.dumps(summarize(data)))
    matched = [pair for pair in data if all(timing_ok(w) for w in pair)]
    if matched:
        print("timing", json.dumps(summarize(matched)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seed", type=int)
    parser.add_argument("groups", type=Path, nargs=3)
    args = parser.parse_args()
    compare(pairs([[json.loads(line) for line in path.read_text().splitlines()]
                   for path in args.groups], args.seed))
