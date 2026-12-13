"""Compare sustained Base and Glide with the same two-user schedule."""
import argparse
import json
from pathlib import Path

from check_dualrun import audit
from check_matched_upload import matched, samples
from check_rx import MIB, observation
from check_share import check, latency


def compare(base, glide, profile, digest, *, partial=False):
    check(profile in ("clean", "weak") and len(base) == len(glide), "unmatched endurance trial")
    seen, runs = set(), {}
    for mode, rows in (("base", base), ("glide", glide)):
        run = audit(rows, "cadence", digest, partial, repeat_us=30000, weak=profile == "weak", endurance=True)
        traces = [observation(row, mode, detail=True) for row in rows]
        for row in rows:
            for peer in row["peers"]:
                for field in ("fresh", "upload_fresh"):
                    if peer.get(field):
                        key = tuple(map(tuple, peer[field]))
                        check(key not in seen, "duplicate request series")
                        seen.add(key)
        rates = {}
        for j, op in enumerate("du"):
            total = sum(row["peers"][0]["events"][j]["streams"][0][-1] for row in rows)
            rates[op] = round(len(rows)*64*MIB*8000/total, 4)
        beats = [(b-a)/1e6 for row in rows for a, b in row["peers"][1]["events"][1]["beats"][:20]]
        run.update(traces=traces, rates=rates, prefix_echo=latency(beats),
                   promotions=sum(bool(t["promoted"]) for t in traces))
        runs[mode] = run
    check(len(seen) == 6*len(base), "missing request series")

    def pair(start, stop):
        points = [samples([dict(row, window=j) for j, row in enumerate(rows[start:stop])])
                  for rows in (base, glide)]
        return matched(*points, windows=stop-start)

    result = pair(0, len(base))
    for mode, key in (("base", "reference"), ("glide", "candidate")):
        original = runs[mode]["summary"]["latency"]["upload_active"]
        check(all(original[q] == result["active"][key][q] for q in ("n", "p50", "p95", "p99")),
              "active summary mismatch")
    return dict(profile=profile, digest=digest, complete=all(r["complete"] for r in runs.values()),
                runs=runs, paired=result,
                blocks=[pair(i, min(i+15, len(base))) for i in range(0, len(base), 15)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("clean", "weak"))
    parser.add_argument("base", type=Path)
    parser.add_argument("glide", type=Path)
    parser.add_argument("digest")
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    data = [[json.loads(line) for line in path.read_text().splitlines()] for path in (args.base, args.glide)]
    print(json.dumps(compare(*data, args.profile, args.digest, partial=args.partial), indent=2))
