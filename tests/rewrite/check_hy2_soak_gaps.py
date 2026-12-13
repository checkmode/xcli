"""Separate upload stalls, local send completion and resource drift in a complete soak."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_hy2_scoped_soak import check, pct, require, timing_ok, upload_phases


def summary(windows):
    gaps = []
    for w in windows:
        phase = upload_phases(w)
        block = phase["gap_block"]
        start, end = phase["gap_seconds"]
        # sent[0] is dispatch, sent[1] the upload opcode, sent[2] the first block.
        local = w["sent"][block + 1]
        gaps.append((w["index"], block, round((end-start)*1000, 3),
                     round((end-local)*1000, 3), timing_ok(w)))
    return dict(
        count=len(windows),
        upload_ms=[round(pct([w["up"] for w in windows], p)*1000, 3) for p in (50, 95, 99)],
        worst_gap_ms=[pct([g[2] for g in gaps], p) for p in (50, 95, 99)],
        stalls=[g for g in gaps if g[2] > 100],
        idle_mib=[[round(median(w["rss"][i] for w in part) / 2**20, 2) for i in range(2)]
                  for part in (windows[:10], windows[-10:])],
    )


def compare(stock, treatment):
    require(stock[0].get("rtt_ms", 40) == treatment[0].get("rtt_ms", 40))
    require(stock[0]["hashes"] == treatment[0]["hashes"])
    require(stock[0].get("upload_offset", 10) == treatment[0].get("upload_offset", 10))
    a, b = check(stock, "stock"), check(treatment, "bounded")
    for key in ("marks", "received", "sent"):
        require(len({tuple(w[key]) for w in a+b}) == len(a+b))
    paired = [i for i, (x, y) in enumerate(zip(a, b)) if timing_ok(x) and timing_ok(y)]
    results = dict(stock=summary(a), treatment=summary(b))
    if paired:
        results["stock_timing"] = summary([a[i] for i in paired])
        results["treatment_timing"] = summary([b[i] for i in paired])
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("treatment", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(*(list(map(json.loads, p.read_text().splitlines()))
                               for p in (args.stock, args.treatment)))))
