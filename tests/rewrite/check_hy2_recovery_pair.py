"""Compare the same post-restoration intervals, including stalled and short reads."""

import argparse
import json
import re
from pathlib import Path
from statistics import median

from check_hy2_fair import checked_probes, pct, require
from check_hy2_interactive import replace_timing_pairs
from hy2_recovery_pair import RESTORE, plan


def check_relief(row):
    last = 0
    for t, base, delay, queued, delivered, old, step, bump in row.get("relief", []):
        require(row["variant"] == 1 and last < t < 60)
        require(all(type(v) is int for v in (base, delay, queued, delivered, old, step, bump)))
        require(min(base, queued, delivered, old, bump) > 0)
        require(delay < max(3000000, base // 12))
        require(delivered > queued + queued // 16 and delivered >= old * 17 // 20)
        require(step - bump in (old // 16, old // 4))
        require(step <= old // 3 and bump * base * 5 <= 16384 * 10**9 * 4)
        last = t


def check(rows, *, steady_only=False):
    schedule = [item for item in plan() if not steady_only or item[0] == "steady"]
    require(len(rows) == len(schedule))
    hashes = rows[0]["hashes"]
    require(len(hashes) == len(set(hashes)) == 3)
    require(all(re.fullmatch("[0-9a-f]{64}", h) for h in hashes))
    require(len({str(r["marks"]) for r in rows}) == len(rows))
    for r, expected in zip(rows, schedule):
        require((r["profile"], r["bulk"], r["variant"]) == expected)
        require(r["hashes"] == hashes and r["mode"] == "both" and r["wait"] is False)
        require(
            isinstance(r["steps"], int) and 0 <= r["steps"] <= 60 and (r["variant"] or not r["steps"])
        )
        check_relief(r)
        commits = r.get("commits", 0)
        require(type(commits) is int and 0 <= commits <= r["steps"])
        i = r["bulk"]
        require(len(r["marks"]) == 2 and r["marks"][1 - i] == [])
        m = r["marks"][i]
        require(len(m) == 192 and sorted(m) == m and 0 < m[0] < m[-1] < 60)
        if r["profile"] in ("early", "late"):
            require(m[-1] > RESTORE[r["profile"]] + 0.25)
        checked_probes(r)


def times(row):
    return row["marks"][row["bulk"]]


def summary(group):
    def mid(fn):
        return round(median(fn(r) for r in group), 3)

    values = []
    for idx in (0, 1):
        echoes = [delay + ms for r in group for delay, ms, size in r["probes"][r["bulk"] ^ idx] if size]
        values.append([pct(echoes, p) for p in (50, 95, 99)])
    result = dict(
        seconds=mid(lambda r: times(r)[-1]),
        mbps=mid(lambda r: 192 * 65536 * 8 / 1e6 / times(r)[-1]),
        echoes=values,
        failed=sum(not size for r in group for p in r["probes"] for _, _, size in p),
        steps=[r["steps"] for r in group],
        drops=[r["drops"][1] for r in group],
        cpu=mid(lambda r: sum(r["cpu"])),
        rss=mid(lambda r: r["peak"] / 2**20),
    )
    if any("commits" in r for r in group):
        result["commits"] = [r["commits"] for r in group]
    profile = group[0]["profile"]
    if any("relief" in r for r in group):
        result["growth_seconds"] = [[e[0] for e in r["relief"]] for r in group]
    if profile in ("early", "late"):
        restore = RESTORE[profile]
        result["mib_at_restore"] = mid(lambda r: sum(t <= restore for t in times(r)) / 16)
        result["next_250ms_mib"] = mid(
            lambda r: sum(restore < t <= restore + 0.25 for t in times(r)) / 16
        )
    return result


def load(paths):
    rows, *retries = ([json.loads(l) for l in p.read_text().splitlines()] for p in paths)
    for group in retries:
        rows = replace_timing_pairs(
            rows, group, ("profile", "bulk", "variant", "hashes", "mode", "wait")
        )
    check(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, nargs="+")
    rows = load(parser.parse_args().data)
    print(rows[0]["hashes"])
    for profile in RESTORE:
        baseline, trial = (
            [r for r in rows if r["profile"] == profile and r["variant"] == v] for v in (0, 1)
        )
        print(profile, "baseline", json.dumps(summary(baseline)))
        print(profile, "trial", json.dumps(summary(trial)))
        print(
            "paired goodput changes (%)",
            *[round(100 * (times(a)[-1] / times(b)[-1] - 1), 3) for a, b in zip(baseline, trial)]
        )
