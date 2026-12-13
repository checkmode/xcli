"""Audit two continuous synthetic fixed-exit streams for 45 windows."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_share import SECOND, check, latency, resources, split_trial, transition, upload_overlap

ARMS = ("base", "elastic", "lease", "join", "cadence")
NAMES = ("client", "core", "peer")
COUNT = 45


def summarize(windows):
    latencies = {}
    for k in windows[0]["samples"]:
        values = [ms for r in windows for ms in r["samples"][k]]
        latencies[k] = dict(n=len(values), worst=max(values), over500=sum(t > 500 for t in values),
                            **latency(values))
    starts = {}
    for k in ("peer0", "peer1"):
        series = [r["samples"][k] for r in windows]
        starts[k] = dict(first=latency([s[0] for s in series]), second=latency([s[1] for s in series]),
                         third=latency([s[2] for s in series]), rest=latency([v for s in series for v in s[3:]]))
    return dict(windows=len(windows), latency=latencies, starts=starts,
                transition=latency([r["transition"]["peers"][1]["before_ms"] for r in windows]),
                rates={op: median(r["rates"][op] for r in windows) for op in "du"},
                early_gaps=sum(r["gap_ms"] > 100 for r in windows),
                first16_ms=median(r["first16_ms"] for r in windows),
                rest_ms=median(r["rest_ms"] for r in windows),
                peak_mib=max(r["peak"] for r in windows),
                drops={q: sum(r["drops"][q] for r in windows) for q in ("20:", "40:")})


def audit(rows, arm, digest, partial=False, *, repeat_us=None, weak=False, endurance=False):
    check(not endurance or (repeat_us == 30000 and (arm in ("cadence", "forecast") or (weak and arm == "center"))), "invalid endurance settings")
    count = COUNT if repeat_us is None or endurance else 4
    check((repeat_us is None and not weak) or
          (repeat_us in (30000, 62500, 95000) and arm in ("join", "cadence", "follow", "forecast", "center")), "bad repeat")
    check((arm in ARMS or (arm in ("follow", "forecast", "center") and repeat_us == 30000)) and len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "bad identity")
    check(len(rows) == count or (partial and 0 < len(rows) < count), "incomplete sustained trial")
    history = arm if arm in ("join", "cadence", "follow", "forecast", "center") else None
    records = [[], []]
    prev, end, windows = {}, 0, []
    for index, row in enumerate(rows):
        offset = row["offset_ns"]
        check(row["window"] == index and row["continuity"] == [index, count+index]
              and type(offset) is int and (end <= offset < end+SECOND if index else offset == 0),
              "persistent sequence or timing mismatch")
        check(row["lease_trial"] is True and row["cross_window"] is True
              and not {"flight", "backlog", "drift_ns"}.intersection(row), "wrong workload")
        profile = "cross-far" if index % 2 else "cross-step"
        check(row.get("first_us") == repeat_us, "wrong first arrival")
        if repeat_us is not None:
            for peer in row["peers"]:
                for requests in (peer["fresh"], peer.get("upload_fresh") or []):
                    if requests:
                        check(requests[0][0] < (repeat_us+5000)*1000, "late first arrival")
        run = split_trial(row, profile, digest, "lease" if history else arm, reused=index > 0,
                          history=history, first_us=repeat_us or 62500, weak_repeat=weak)
        run["exit_policy"] = row["outbound"]["group"]
        run["transition"] = transition(row)
        totals = row["cumulative"]
        check(set(totals) == set(run["stats"]) and all(type(v) is int and v == prev.get(k, 0)+run["stats"][k]
              for k, v in totals.items()), "non-contiguous preparation counters")
        prev = totals
        end = offset+max(p["elapsed_ns"] for p in row["peers"])
        for observer, peer in enumerate(row["peers"]):
            records[observer].extend(peer["resources"])
        bulk = row["peers"][0]
        for op, event in zip("du", bulk["events"]):
            run["samples"]["bulk_echo_"+op] = [round((b-a)/1e6, 3) for a, b in event["beats"]]
        chunks = bulk["events"][1]["streams"][0][2:-1]
        run.update(index=index, timing=row["timing"], offset_s=round(offset/SECOND, 3),
                   first16_ms=round(chunks[63]/1e6, 3), rest_ms=round((chunks[-1]-chunks[63])/1e6, 3),
                   gap_ms=round(max(b-a for a, b in zip(chunks, chunks[1:64]))/1e6, 3),
                   overlap=upload_overlap(row))
        windows.append(run)
    # Both observers read the same processes. Reject regressions in either
    # sequence and report only the bulk observer's combined resource totals.
    usage, _ = [resources(r, len(r)-1, interval=1, names=NAMES) for r in records]
    check(end >= len(rows)*40*SECOND, "short observation")
    return dict(arm=arm, digest=digest, complete=len(rows) == count, elapsed_s=round(end/SECOND, 3),
                usage=usage, stats=prev, summary=summarize(windows),
                repeated=summarize(windows[1:]) if len(windows) > 1 else None,
                phases={key: summarize(group) for key in ("normal", "far")
                        if (group := [w for w in windows if w["timing"] == key])},
                blocks=[summarize(windows[i:i+15]) for i in range(0, len(windows), 15)],
                windows=windows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=ARMS)
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(line) for line in args.path.read_text().splitlines()],
                           args.arm, args.digest, args.partial), indent=2))
