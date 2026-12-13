"""Verify alternating link and listener treatments; separate interactive and download latency."""

import argparse
import json
import re
from pathlib import Path
from statistics import median
from check_hy2_fair import checked_probes, pct, require
from hy2_interactive import plan


def bad_pairs(rows):
    require(len(rows) == 24)
    return sorted(
        {
            idx // 2 + 1
            for idx, r in enumerate(rows)
            if r["lag99_ms"] >= 5 or any(delay >= 50 for peer in r["probes"] for delay, _, _ in peer)
        }
    )


def replace_timing_pairs(rows, replacements, keys):
    bad = bad_pairs(rows)
    require(len(replacements) == 2 * len(bad) and len(bad) > 0)
    result = rows.copy()
    for index, pair in enumerate(bad):
        start = 2 * (pair - 1)
        for offset in range(2):
            old = rows[start + offset]
            new = replacements[2 * index + offset]
            require(all(old[k] == new[k] for k in keys))
            require(old["marks"] != new["marks"])
            result[start + offset] = new
    return result


def retry(rows, replacements, *more):
    result = rows
    for group in (replacements, *more):
        result = replace_timing_pairs(
            result, group, ("role", "mode", "bulk", "fair", "identity", "wait")
        )
    check(result)
    return result


def check(rows):
    schedule = list(plan())
    require(len(rows) == len(schedule))
    identity = rows[0]["identity"]
    require(identity["stock"] != identity["candidate"])
    require(all(re.fullmatch("[0-9a-f]{64}", identity[k]) for k in ("candidate", "stock")))
    require(len({str(row["marks"]) for row in rows}) == len(schedule))
    for row, expected in zip(rows, schedule):
        require(row["identity"] == identity and row["wait"] is False)
        require((row["role"], row["bulk"], row["mode"], row["fair"]) == expected)
        bulk = row["bulk"]
        require(len(row["marks"]) == 2 and row["marks"][1 - bulk] == [])
        m = row["marks"][bulk]
        require(len(m) == 192 and m == sorted(m) and 0 < m[0] < 4 < m[-1] < 60)
        checked_probes(row)


def stats(group):
    def values(r, i):
        return [t + lat for t, lat, _ in r["probes"][r["bulk"] ^ i][:32] if not isinstance(lat, str)]

    out = {}
    for i, role in enumerate(("download", "interactive")):
        sample = [x for r in group for x in values(r, i)]
        out[role] = dict(
            ms=[pct(sample, p) for p in (50, 95, 99)],
            p95=[pct(values(r, i), 95) for r in group],
            slow=sum(t > 500 for t in sample),
            failed=32 * len(group) - len(sample),
        )

    def middle(f):
        return round(median(f(r) for r in group), 3)

    return dict(
        **out,
        mbps=middle(lambda r: 192 * 65536 * 8 / 1e6 / r["marks"][r["bulk"]][-1]),
        drops=middle(lambda r: r["drops"][1]),
        interactive_drops=sum(r["lost"][1 - r["bulk"]] for r in group),
        cpu=middle(lambda r: sum(r["cpu"])),
        rss=middle(lambda r: r["peak"] / 2**20)
    )


def report(rows):
    check(rows)
    print(rows[0]["identity"])
    print(
        "all probe errors", sum(size == 0 for r in rows for peer in r["probes"] for _, _, size in peer)
    )
    for role in ("off", "light", "bulk", "both"):
        for fair in (False, True):
            group = [r for r in rows if r["role"] == role and r["fair"] == fair]
            print(role, "fair" if fair else "fifo", json.dumps(stats(group)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("--retry", action="append", type=Path)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.data.read_text().splitlines()]
    if args.retry:
        rows = retry(
            rows, *[[json.loads(line) for line in path.read_text().splitlines()] for path in args.retry]
        )
    report(rows)
