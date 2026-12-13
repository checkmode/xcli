"""Check fresh-session BBR minimum-RTT updates against upload delivery gaps."""

import json
from pathlib import Path
import sys

from check_hy2_fair import require
from check_hy2_upload_phases import summarize


def audit(events, offset, row):
    require(events and events[0][1] == "sample")
    previous, last, active = 0, -1, None
    pending = False
    intervals, resets = [], []
    for t, event, age, prior, value, expired, quiet in events:
        require(last <= t < 30 and event in ("sample", "enter", "exit"))
        require(all(type(n) is int and n >= 0 for n in (age, prior, value, expired, quiet)))
        require(prior == previous and expired <= 1 and quiet <= 1)
        require(pending == (event == "enter"))
        last = t
        if event == "sample":
            require(value > 0 and expired == (prior > 0 and age > 10**10))
            require(expired or not prior or value < prior)
            pending = bool(expired and not quiet and active is None)
            previous = value
            resets.append(t)
        elif event == "enter":
            require(value == 0 and expired and not quiet and age == 0)
            active, pending = t, False
        else:
            require(active is not None and not value and not expired and t > active)
            intervals.append((active, t))
            resets.append(t)
            active = None
    require(not pending and active is None)
    start, end = row["gap_seconds"]
    overlap = sum(max(0, min(end + offset, b) - max(start + offset, a)) for a, b in intervals)
    prior = max(t for t in resets if t < offset)
    return dict(
        mode=row["mode"], pair=row["pair"], offset=offset,
        reset=prior, due=round(prior + 10, 6),
        intervals=intervals, overlap_ms=round(overlap * 1000, 3),
        total_ms=row["ms"][-2], gap_ms=row["ms"][-1],
        errors=row["errors"], timing_ok=row["timing_ok"],
    )


def compare(files):
    hashes = None
    for offset, first, paths in [(10, "stock", files[:2]), (13, "bounded", files[2:])]:
        left, right = [[json.loads(line) for line in Path(p).read_text().splitlines()] for p in paths]
        if hashes is None:
            hashes = left[0]["hashes"]
        require(left[0]["hashes"] == hashes)
        for i, row in enumerate(summarize(left, right, first, offset)):
            w = (left, right)[i % 2][3 * (i // 2) + 1]
            print(json.dumps(audit(w["minimum"], offset, row)))


if __name__ == "__main__":
    require(len(sys.argv) == 5)
    compare(sys.argv[1:])
