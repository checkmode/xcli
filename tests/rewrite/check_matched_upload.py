"""Match upload-phase requests by pair, window and sequence number."""
import argparse
import json
from pathlib import Path
from statistics import mean, median

from check_recur import compare
from check_share import check, latency


def samples(rows):
    points = {}
    for row in rows:
        bulk, peer = row["peers"]
        chunks = bulk["events"][1]["streams"][0][2:-1]
        gaps = [(a, b) for a, b in zip(chunks[:63], chunks[1:64]) if b-a > 100_000_000]
        beats = peer["events"][1]["beats"]
        for j, (a, b) in enumerate(peer["upload_fresh"]):
            key = row["window"], j
            check(key not in points, "duplicate window and index")
            # Even positions start 30–95 ms after a scheduled heartbeat.
            # Check ordering against actual dispatch times.
            echo = None
            if j % 2 == 0:
                start, end = beats[j//2]
                check(0 <= a-start <= 150_000_000, "unmatched heartbeat")
                echo = round((end-start)/1e6, 3)
            points[key] = (round((b-a)/1e6, 3), a < chunks[-1],
                           any(x <= a < y for x, y in gaps), echo)
    return points


def metrics(points, keys):
    times = [points[k][0] for k in sorted(keys)]
    return dict(n=len(times), mean=round(mean(times), 3), slow=sum(t > 210 for t in times), **latency(times))


def matched(a, b, *, windows=4):
    expected = {(i, j) for i in range(windows) for j in range(72)}
    check(windows > 0 and a.keys() == b.keys() == expected, "unmatched upload positions")
    left, right = ({k for k, v in arm.items() if v[1]} for arm in (a, b))
    both = left & right
    first = {k for k in a if k[1] < 40}
    check(first <= both, "fixed five-second prefix exceeds upload")
    results = {}
    for group, x, y in (("active", left, right), ("common", both, both),
                        ("first40", first, first), ("all", set(a), set(b))):
        base, trial = metrics(a, x), metrics(b, y)
        item = dict(reference=base, candidate=trial, delta_ms=round(trial["p95"]-base["p95"], 3))
        if group != "active":
            diffs = [b[k][0]-a[k][0] for k in sorted(x)]
            item.update(median_delta_ms=round(median(diffs), 3), mean_delta_ms=round(mean(diffs), 3),
                        faster=sum(v < 0 for v in diffs))
        results[group] = item
    results["gap_counts"] = {name: sum((a[k][2], b[k][2]) == flags for k in both)
                             for name, flags in (("neither", (False, False)), ("both", (True, True)),
                                                 ("reference", (True, False)), ("candidate", (False, True)))}
    def contrast(keys):
        fresh = [b[k][0]-a[k][0] for k in keys]
        echo = [b[k][3]-a[k][3] for k in keys]
        return dict(n=len(keys), fresh_ms=round(mean(fresh), 3), echo_ms=round(mean(echo), 3),
                    difference_ms=round(mean(fresh)-mean(echo), 3))
    # Exclude the first two requests to separate setup from the later load.
    even = sorted(k for k in first if k[1] >= 2 and k[1] % 2 == 0)
    results["echo"] = contrast(even)
    results["settled"] = contrast([k for k in even if k[1] >= 16])
    return results


def analyze(rows, profile, digest, follow):
    report = compare(rows, profile, digest, follow=follow)
    pairs = []
    for i, pair in enumerate(report["pairs"]):
        start = 8*i
        runs = report["runs"][2*i:2*i+2]
        cells = {r["arm"]: samples(rows[start+4*j:start+4*j+4]) for j, r in enumerate(runs)}
        result = matched(cells[report["reference"]], cells[report["candidate"]])
        for key in ("reference", "candidate"):
            run, = [r for r in runs if r["arm"] == report[key]]
            original = run["summary"]["latency"]["upload_active"]
            check(all(original[q] == result["active"][key][q] for q in ("n","p50","p95","p99")),
                  "active summary mismatch")
        pairs.append(dict(pair=i+1, first_us=pair["first_us"], **result))
    return dict(profile=profile, digest=digest, reference=report["reference"],
                candidate=report["candidate"], pairs=pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("clean", "weak"))
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    parser.add_argument("--follow", action="store_true")
    args = parser.parse_args()
    print(json.dumps(analyze([json.loads(s) for s in args.path.read_text().splitlines()],
                             args.profile, args.digest, args.follow), indent=2))
