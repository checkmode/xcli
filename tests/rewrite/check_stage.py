"""Match peer requests to exit stages under changes in QUIC refill policy."""
import argparse
import json
from pathlib import Path
from statistics import mean

from check_dualrun import audit
from check_forecast import idle_schedule, openings
from check_matched_upload import matched, samples
from check_rx import MIB, observation
from check_share import SECOND, check, latency

ORDER = "base glide step glide step base step base glide".split()


def stages(row):
    peer = row["peers"][1]
    by_position = {}
    for raw in row["stages"]:
        check(len(raw) == 6 and all(type(v) is int for v in raw), "invalid stage trace")
        j, *points = raw
        phase = int(points[-1] >= 20*SECOND)
        check(0 <= j < 72 and (phase, j) not in by_position and points == sorted(points),
              "bad stage sequence")
        check(j or row["heads"][phase] == points, "mismatched stage head")
        start, end = peer[("fresh", "upload_fresh")[phase]][j]
        accept, greeting, auth, command, payload = [v-phase*20*SECOND for v in points]
        check(start-2*SECOND < accept and start < auth < command < payload < end, "invalid stage times")
        times = (start, auth, command, payload, end)
        values = [round((b-a)/1e6, 3) for a, b in zip(times, times[1:])]
        by_position[phase, j] = dict(zip(("auth", "connect", "payload", "reply"), values),
                                     prepared=greeting < start, total=round((end-start)/1e6, 3))
    check(len(by_position) == 144, "missing peer stages")
    return [[by_position[i, j] for j in range(72)] for i in range(2)]


def distribution(series):
    return {key: dict(mean=round(mean(t[key] for t in series), 3), **latency([t[key] for t in series]))
            for key in ("auth", "connect", "payload", "reply", "total")}


def compare(rows, profile, digest, partial=False):
    check(profile in ("clean", "weak") and (len(rows) == 36 or (partial and 0 < len(rows) < 36)),
          "invalid stage rotation")
    seen, runs, rotations = set(), [], []
    for i, mode in enumerate(ORDER):
        block = rows[4*i:4*i+4]
        if not block:
            break
        run = audit(block, "center", digest, partial, repeat_us=30000, weak=profile == "weak")
        pauses = (100, 300, 480)
        delays = (0,)+pauses[i//3:]+pauses[:i//3]
        drained = idle_schedule(block, delays, stages=True)
        traces = [observation(row, mode, detail=True) for row in block]
        heads = openings(block, "center")
        for row in block:
            for peer in row["peers"]:
                for field in ("fresh", "upload_fresh"):
                    if peer.get(field):
                        key = tuple(map(tuple, peer[field]))
                        check(key not in seen, "duplicate request series")
                        seen.add(key)
        check(len(seen) == 3*(4*i+len(block)), "missing series")
        phases = [stages(row) for row in block]
        later = [t for _, upload in phases for t in upload[1:40]]
        echo = [(b-a)/1e6 for row in block for a,b in row["peers"][1]["events"][1]["beats"][1:20]]
        rates = {op: round(len(block)*64*MIB*8000/sum(row["peers"][0]["events"][j]["streams"][0][-1]
                 for row in block), 4) for j,op in enumerate("du")}
        run.update(mode=mode, later=distribution(later), echo=latency(echo), rates=rates,
                   ready=sum(t["prepared"] for t in later), heads=heads, traces=traces, drained_fds=drained)
        runs.append(run)
        if i % 3 == 2 and run["complete"]:
            cells = {ORDER[j]: samples(rows[4*j:4*j+4]) for j in range(i-2, i+1)}
            group = {r["mode"]: r for r in runs[-3:]}
            paired = {}
            for ref in ("base", "glide"):
                result = matched(cells[ref], cells["step"])
                for mode_name, key in ((ref, "reference"), ("step", "candidate")):
                    original = group[mode_name]["summary"]["latency"]["upload_active"]
                    check(all(original[q] == result["active"][key][q] for q in ("n", "p50", "p95", "p99")),
                          "mismatched positions")
                paired[ref] = result
            rotations.append(paired)
    return dict(profile=profile, digest=digest, complete=len(rotations) == 3, runs=runs, rotations=rotations)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("clean", "weak"))
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    print(json.dumps(compare([json.loads(line) for line in args.path.read_text().splitlines()],
                             args.profile, args.digest, args.partial), indent=2))
