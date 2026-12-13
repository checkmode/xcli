"""Reconcile idle predictions, authenticated exit stages and complete peer requests."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_dualrun import NAMES, audit
from check_matched_upload import matched, samples
from check_share import SECOND, check, resources

ORDER = ("cadence", "forecast", "forecast", "cadence", "cadence", "forecast")


def openings(rows, arm, *, count=4):
    previous = [0, 0]
    result = []
    for i, row in enumerate(rows):
        raw, carried = row["raw_listeners"], row["carried"]
        check(len(raw) == len(carried) == 2 and all(type(n) is int and n >= 0 for n in raw+carried),
              "invalid raw exit counts")
        check(carried == [0, 0] or (arm in ("forecast", "center") and 1 <= i < count-1 and carried == [0, 1]),
              "unexpected prediction balance")
        check([n+x-y for n, x, y in zip(raw, previous, carried)] == row["listeners"] and
              row["raw_prepared"] == row["cumulative"]["prepared"]+sum(carried), "unreconciled predictions")
        check(len(row["heads"]) == 2, "missing head")
        for phase, field in enumerate(("fresh", "upload_fresh")):
            points = row["heads"][phase]
            check(len(points) == 5 and all(type(v) is int for v in points) and sorted(points) == points,
                  "invalid exit stages")
            start, end = row["peers"][1][field][0]
            base = phase*20*SECOND
            accept, greeting, auth, command, payload = [x-base for x in points]
            check(start < auth < command < payload < end and start-2*SECOND < accept,
                  "exit stages outside first request")
            if accept < start:
                # Opening the initial persistent echo can prepare one spare.
                check((not i and not phase) or (arm in ("forecast", "center") and i and (phase or previous[1] or accept >= 0)),
                      "unexpected pre-open")
            result.append(dict(window=i, phase=field, prepared=greeting < start,
                               accept_ms=round((accept-start)/1e6, 3), greeting_ms=round((greeting-start)/1e6, 3),
                               auth_ms=round((auth-start)/1e6, 3), connect_ms=round((command-auth)/1e6, 3),
                               payload_ms=round((payload-command)/1e6, 3), reply_ms=round((end-payload)/1e6, 3),
                               total_ms=round((end-start)/1e6, 3)))
        previous = carried
    return result


def idle_schedule(rows, delays, *, stages=False):
    end = 0
    for i, row in enumerate(rows):
        delay = delays[i]
        actual = row["idle_ns"]
        check(row["idle_ms"] == delay and type(actual) is int and delay*10**6 <= actual < (delay+20)*10**6,
              "incorrect idle duration")
        check(not i or row["offset_ns"]-end >= actual, "idle exceeds gap")
        end = row["offset_ns"]+max(p["elapsed_ns"] for p in row["peers"])
        fields = {"credit", "rx_mode", "stream_kib", "stages"}
        check(fields.intersection(row) == (fields if stages else set()) and ("drained" in row) == (i == len(delays)-1),
              "unexpected overlay or missing final drain")
    if len(rows) == len(delays):
        last = rows[-1]
        for peer in last["peers"]:
            drained = resources([peer["resources"][-1], last["drained"]], 1, interval=1, names=NAMES)
        return drained["final_fds"]


def compare(rows, profile, digest, partial=False, *, center=False):
    order = ("forecast", "center", "center", "forecast", "forecast", "center") if center else ORDER
    check(profile in ("clean", "weak") and (len(rows) == 24 or (partial and 0 < len(rows) < 24)),
          "invalid forecast trial")
    runs, pairs, seen = [], [], set()
    for i, arm in enumerate(order):
        block = rows[4*i:4*i+4]
        if not block:
            break
        run = audit(block, arm, digest, partial, repeat_us=30000, weak=profile == "weak")
        if center:
            pauses = (100, 300, 480)
            schedule = (0,)+pauses[i//2:]+pauses[:i//2]
            run["drained_fds"] = idle_schedule(block, schedule)
        else:
            check(all(not {"drained", "idle_ms", "idle_ns", "credit", "rx_mode", "stream_kib"}.intersection(row) for row in block), "unexpected timing change")
        for row in block:
            for peer in row["peers"]:
                for field in ("fresh", "upload_fresh"):
                    if peer.get(field):
                        key = tuple(map(tuple, peer[field]))
                        check(key not in seen, "duplicate request series")
                        seen.add(key)
        check(len(seen) == 3*(4*i+len(block)), "missing request series")
        heads = openings(block, arm)
        first = [h["total_ms"] for h in heads if h["phase"] == "upload_fresh"]
        run["goodput"] = {op: round(len(block)*64*(1<<20)*8000/sum(
            row["peers"][0]["events"][j]["streams"][0][-1] for row in block), 4) for j, op in enumerate("du")}
        run.update(heads=heads, first=first, dials=sum(sum(r["raw_listeners"]) for r in block))
        runs.append(run)
        if i % 2 and run["complete"]:
            a, b = sorted(runs[-2:], key=lambda x: x["arm"] != order[0])
            cells = {r["arm"]: samples(rows[4*j:4*j+4]) for j, r in enumerate(runs[-2:], i-1)}
            metrics = matched(cells[order[0]], cells[order[1]])
            for run, key in ((a, "reference"), (b, "candidate")):
                original = run["summary"]["latency"]["upload_active"]
                check(all(original[q] == metrics["active"][key][q] for q in ("n", "p50", "p95", "p99")),
                      "mismatched active prefix")
            pairs.append(dict(extra_dials=b["dials"]-a["dials"], matched=metrics,
                              first_delta_ms=[round(y-x, 3) for x, y in zip(a["first"], b["first"])],
                              repeated_gain_pct=round(100*(1-median(b["first"][1:])/median(a["first"][1:])), 3)))
    return dict(profile=profile, digest=digest, complete=len(pairs) == 3, runs=runs, pairs=pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("clean", "weak"))
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--center", action="store_true", help="Forecast versus centered lease with shifted intervals")
    args = parser.parse_args()
    print(json.dumps(compare([json.loads(line) for line in args.path.read_text().splitlines()],
                             args.profile, args.digest, args.partial, center=args.center), indent=2))
