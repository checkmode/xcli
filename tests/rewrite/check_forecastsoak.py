"""Audit continuous predictions under a controlled change in burst timing."""
import argparse
import json
from pathlib import Path

from check_dualrun import COUNT, audit
from check_forecast import idle_schedule, openings
from check_matched_upload import matched, samples
from check_share import check, latency


def session(rows, arm, profile, digest, partial, seen):
    run = audit(rows, arm, digest, partial, repeat_us=30000, weak=profile == "weak", endurance=True)
    heads = openings(rows, arm, count=COUNT)
    delays = [0]*15+[100, 300, 480]*5+[0]*15
    drained = idle_schedule(rows, delays)
    if drained is not None:
        run["drained_fds"] = drained
    for row in rows:
        for peer in row["peers"]:
            for field in ("fresh", "upload_fresh"):
                if peer.get(field):
                    key = tuple(map(tuple, peer[field]))
                    check(key not in seen, "duplicate request series")
                    seen.add(key)
    run["goodput"] = {op: round(len(rows)*64*(1<<20)*8000/sum(
        r["peers"][0]["events"][j]["streams"][0][-1] for r in rows), 4) for j, op in enumerate("du")}
    run.update(heads=heads, dials=sum(sum(r["raw_listeners"]) for r in rows))
    for i, block in enumerate(run["blocks"]):
        group = heads[30*i:30*i+30]
        for k, name in enumerate(("download", "upload")):
            subset = group[k::2]
            block[name] = dict(prepared=sum(h["prepared"] for h in subset),
                               **latency([h["total_ms"] for h in subset]))
    return run


def compare(reference, candidate, profile, digest, *, partial=False, center=False):
    check(not center or profile == "weak", "unexpected center profile")
    arms = ("forecast", "center") if center else ("cadence", "forecast")
    check(profile in ("clean", "weak") and len(reference) == len(candidate), "unmatched sessions")
    seen = set()
    runs = {arm: session(rows, arm, profile, digest, partial, seen)
            for arm, rows in zip(arms, (reference, candidate))}
    n = len(reference)
    check(len(seen) == 6*n, "missing request series")

    def pair(start, stop):
        cells = [samples([dict(row, window=i) for i, row in enumerate(rows[start:stop])])
                 for rows in (reference, candidate)]
        return matched(*cells, windows=stop-start)

    result = pair(0, n)
    for arm, key in zip(arms, ("reference", "candidate")):
        original = runs[arm]["summary"]["latency"]["upload_active"]
        check(all(original[q] == result["active"][key][q] for q in ("n", "p50", "p95", "p99")),
              "unmatched upload summary")
    return dict(profile=profile, digest=digest, complete=n == COUNT, runs=runs, paired=result,
                blocks=[pair(i, min(i+15, n)) for i in range(0, n, 15)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("clean", "weak"))
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--center", action="store_true", help="Forecast versus Center on the weak profile")
    parser.add_argument("digest")
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    data = [[json.loads(line) for line in path.read_text().splitlines()] for path in (args.reference, args.candidate)]
    print(json.dumps(compare(*data, args.profile, args.digest, partial=args.partial, center=args.center), indent=2))
