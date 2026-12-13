"""Measure recovery of the scoped sender on a 40/16/40 Mbps lab link."""

import json
from pathlib import Path
import sys

from check_hy2_fair import require
from check_hy2_scoped_soak import check, timing_ok
from check_hy2_offset_pairs import progress


def recovery(w):
    rows = w["rates"]
    last = -1
    for t, elapsed, base, smooth, old, delivered, new in rows:
        require(last < t < 30 and elapsed >= max(80000000, 2 * base))
        require(min(base, smooth, old, delivered, new) > 0)
        last = t
    require(any(3.5 < row[0] < 4 for row in rows))
    finish = w["marks"][-1]
    after = [row for row in rows if 4 <= row[0] < finish]
    require(after)
    result = {}
    for name, col in (("target", 6), ("delivery", 5)):
        for mbps in (20, 30, 36):
            result[name + str(mbps)] = next(
                (round((row[0] - 4) * 1000, 3) for row in after if row[col] >= mbps * 125000), None)
    return dict(index=w["index"], timing=timing_ok(w), blocks=progress(w),
                finish_ms=round((finish - 4) * 1000, 3), **result)


if __name__ == "__main__":
    data = list(map(json.loads, Path(sys.argv[1]).read_text().splitlines()))
    for window in check(data, "bounded", 3):
        print(json.dumps(recovery(window)))
