"""Compare fresh Join and Cadence sessions at three first-request offsets."""
import argparse
import json
from pathlib import Path

from check_dualrun import audit
from check_share import check

ORDER = ("join", "cadence", "cadence", "join", "join", "cadence")
OFFSETS = (30000, 62500, 95000)


def compare(rows, profile, digest, partial=False):
    check(profile in ("clean", "weak"), "invalid profile")
    check(len(rows) == 24 or (partial and 0 < len(rows) < 24), "incomplete comparison")
    runs, pairs, seen = [], [], set()
    for i, arm in enumerate(ORDER):
        part = rows[4*i:4*i+4]
        if not part:
            break
        for row in part:
            for peer in row["peers"]:
                identity = tuple(map(tuple, peer["fresh"]))
                check(identity not in seen, "repeated observations")
                seen.add(identity)
        run = audit(part, arm, digest, partial, repeat_us=OFFSETS[i//2], weak=profile == "weak")
        runs.append(run)
        if i % 2 and run["complete"]:
            a, b = sorted(runs[-2:], key=lambda r: r["arm"] != "join")
            gains = {}
            for key in ("summary", "repeated"):
                before, after = a[key], b[key]
                gains[key] = {peer: round(100*(1-after["latency"][peer]["p95"]/before["latency"][peer]["p95"]), 3)
                              for peer in ("peer0", "peer1", "upload_active")}
            pairs.append(dict(first_us=OFFSETS[i//2], p95_reduction_pct=gains,
                              extra_dials=b["stats"]["stale"]-a["stats"]["stale"]))
    return dict(profile=profile, digest=digest, complete=len(pairs) == 3, pairs=pairs, runs=runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("clean", "weak"))
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    print(json.dumps(compare([json.loads(line) for line in args.path.read_text().splitlines()],
                             args.profile, args.digest, args.partial), indent=2))
