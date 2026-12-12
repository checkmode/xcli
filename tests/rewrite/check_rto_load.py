"""Check mixed-load Linux TCP timer trials. Report regressions as well as wins."""
import argparse
import json
from pathlib import Path

from check_native import latency, resources, sample
from check_rto import EVENTS, check


def metrics(rows):
    probes = [s for r in rows for s in r["samples"]]
    beats = [t for r in rows for t in r["heartbeat_ms"]]
    transfers = [s for r in rows for s in r["bulk"]]
    rates = {}
    for op in "du":
        durations = [s["ms"] for s in transfers if s["op"] == op]
        rates[op] = round(len(durations)*8*1048576/1000/sum(durations), 3)
    usage = [resources(r["resources"], 120) for r in rows]
    return dict(
        n=len(probes), ms=latency([s["ms"] for s in probes]),
        scheduled_ms=latency([round(s["lag_ms"]+s["ms"], 3) for s in probes]),
        over350=sum(s["ms"] > 350 for s in probes),
        heartbeat_ms=latency(beats), mbps=rates,
        events={k: sum(r["events"][k] for r in rows) for k in EVENTS},
        cpu_s=round(sum(u["total_cpu_s"] for u in usage), 3),
        peak_mib=max(u["sampled_peak_mib"] for u in usage),
    )


def verify(rows, profile):
    check(profile in ("mixed", "paired") and len(rows) == 6, "expected six runs")
    runs = []
    for row, seed, arm in zip(rows, (17, 17, 43, 43, 77, 77), (0, 1, 1, 0, 0, 1)):
        check((row["profile"], row["seed"], row["floor_us"]) ==
              (profile, seed, arm*60000), "A/B mismatch")
        check(row["frequency"] == 4 and row["mux"] == 1 and row["early"] is True
              and row["edge_loss"] == "1%" and row["hz"] == 100
              and row["throttles"] == 0 and 30 <= row["elapsed"] <= 35,
              "wrong profile or throttling")
        check(len(row["samples"]) == 120 and len(row["bulk"]) == 6
              and row["bytes_per_transfer"] == 1048576, "missing transfers")
        for i, s in enumerate(row["samples"]):
            sample(s, i+1)
            check(s["op"] == "e", "missing echo")
        for i, s in enumerate(row["bulk"]):
            sample(s, 20*i+1)
            check(s["op"] == "du"[i%2], "wrong bulk order")
        check(len(row["heartbeat_ms"]) == 30 and
              all(0 < t <= 1000 for t in row["heartbeat_ms"]), "bad heartbeat")
        check(all(type(row["events"][k]) is int and row["events"][k] >= 0
                  for k in EVENTS), "invalid counter")
        check(len(row["timers"]) == 6, "missing timer snapshots")
        for side in ("up", "down"):
            ticks = [t for snapshot in row["timers"] for t in snapshot[side]]
            check(all(s[side] for s in row["timers"]) and
                  all(type(t) is int and t > 0 for t in ticks), "missing sockets")
            tuned = arm and (side == "up" or profile == "paired")
            check(any(t < 20 for t in ticks) == bool(tuned), "unexpected timer scope")
            if side == "up":
                check(any(t >= 20 for t in ticks), "missing stock upstream")
        runs.append(dict(seed=seed, arm="AB"[arm], **metrics([row])))
    return dict(profile=profile, runs=runs,
                pooled={arm: metrics([r for r in rows if bool(r["floor_us"]) == bool(i)])
                        for i, arm in enumerate("AB")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("mixed", "paired"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(list(map(json.loads, args.path.read_text().splitlines())),
                            args.profile), indent=2))
