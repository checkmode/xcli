"""Audit continuous predictions under a controlled change in burst timing."""
import argparse
import json
from pathlib import Path

from check_dualrun import COUNT, NAMES, audit
from check_forecast import openings
from check_matched_upload import matched, samples
from check_share import check, latency, resources


def session(rows, arm, profile, digest, partial, seen):
    run = audit(rows, arm, digest, partial, repeat_us=30000, weak=profile == "weak", endurance=True)
    heads = openings(rows, arm, count=COUNT)
    end = 0
    for i, row in enumerate(rows):
        delay = (100, 300, 480)[i % 3] if 15 <= i < 30 else 0
        actual = row["idle_ns"]
        check(row["idle_ms"] == delay and type(actual) is int and delay*10**6 <= actual < (delay+20)*10**6,
              "incorrect idle duration")
        check(not i or row["offset_ns"]-end >= actual, "idle exceeds gap")
        end = row["offset_ns"]+max(p["elapsed_ns"] for p in row["peers"])
        check(not {"credit", "rx_mode", "stream_kib"}.intersection(row) and ("drained" in row) == (i == COUNT-1),
              "unexpected overlay or missing final drain")
        for peer in row["peers"]:
            for field in ("fresh", "upload_fresh"):
                if peer.get(field):
                    key = tuple(map(tuple, peer[field]))
                    check(key not in seen, "duplicate request series")
                    seen.add(key)
    if run["complete"]:
        last = rows[-1]
        for peer in last["peers"]:
            drained = resources([peer["resources"][-1], last["drained"]], 1, interval=1, names=NAMES)
        run["drained_fds"] = drained["final_fds"]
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


def compare(cadence, forecast, profile, digest, *, partial=False):
    check(profile in ("clean", "weak") and len(cadence) == len(forecast), "unmatched sessions")
    seen = set()
    runs = {arm: session(rows, arm, profile, digest, partial, seen)
            for arm, rows in (("cadence", cadence), ("forecast", forecast))}
    n = len(cadence)
    check(len(seen) == 6*n, "missing request series")

    def pair(start, stop):
        cells = [samples([dict(row, window=i) for i, row in enumerate(rows[start:stop])])
                 for rows in (cadence, forecast)]
        return matched(*cells, windows=stop-start)

    result = pair(0, n)
    for arm, key in (("cadence", "reference"), ("forecast", "candidate")):
        original = runs[arm]["summary"]["latency"]["upload_active"]
        check(all(original[q] == result["active"][key][q] for q in ("n", "p50", "p95", "p99")),
              "unmatched upload summary")
    return dict(profile=profile, digest=digest, complete=n == COUNT, runs=runs, paired=result,
                blocks=[pair(i, min(i+15, n)) for i in range(0, n, 15)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("clean", "weak"))
    parser.add_argument("cadence", type=Path)
    parser.add_argument("forecast", type=Path)
    parser.add_argument("digest")
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    data = [[json.loads(line) for line in path.read_text().splitlines()] for path in (args.cadence, args.forecast)]
    print(json.dumps(compare(*data, args.profile, args.digest, partial=args.partial), indent=2))
