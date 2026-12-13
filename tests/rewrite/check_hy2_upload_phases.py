"""Compare three alternating fresh process pairs, preserving all observed stalls."""

import argparse
import json
from pathlib import Path

from check_hy2_scoped_soak import check, require, timing_ok, upload_phases


def summarize(left, right, first, offset):
    require(len(left) == len(right) == 9)
    seen = set()
    results = []
    for i in range(3):
        for side, data in enumerate((left, right)):
            mode = first if (i + side) % 2 == 0 else ("bounded" if first == "stock" else "stock")
            batch = data[3 * i : 3 * i + 3]
            require(batch[0].get("rtt_ms", 40) == left[0].get("rtt_ms", 40))
            require(batch[0]["hashes"] == left[0]["hashes"])
            require(batch[0].get("upload_offset", 10) == offset)
            w, = check(batch, mode, 1)
            row = upload_phases(w)
            require(row["bbr"] is not None)
            key = tuple(w["received"])
            require(key not in seen)
            seen.add(key)
            start, stop = row["gap_seconds"]
            overlap = 0
            events = row["bbr"]
            for (t, phase), (end, _) in zip(events, events[1:]):
                if phase == "PROBE_RTT":
                    overlap += max(0, min(end, stop) - max(t, start))
            results.append(dict(
                mode=mode, pair=i + 1, offset=offset, timing_ok=timing_ok(w),
                drops=w["drops"], errors=sum(n == 0 for _, _, n in w["probes"]),
                observed_overlap_ms=round(overlap * 1000, 3), **row,
            ))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", choices=["stock", "bounded"])
    parser.add_argument("offset", type=int)
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    args = parser.parse_args()
    data = [[json.loads(line) for line in f.read_text().splitlines()] for f in (args.left, args.right)]
    for result in summarize(*data, args.first, args.offset):
        print(json.dumps(result))
