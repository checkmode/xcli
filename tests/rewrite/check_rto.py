"""Verify directional TCP experiments and print warm request results."""
import argparse
import json
import math
import statistics
from pathlib import Path

EVENTS = ("TCPTimeouts", "TCPLossProbes", "TCPLossProbeRecovery",
          "TCPSpuriousRTOs", "RetransSegs")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def summarize(samples):
    times = sorted(s["ms"] for s in samples)
    scheduled = sorted(s["ms"] + s["lag_ms"] for s in samples)
    return dict(
        n=len(times),
        scheduled_p99=round(scheduled[math.ceil(len(times)*0.99)-1], 3),
        **{f"p{p}": times[math.ceil(len(times)*p/100)-1] for p in (50, 95, 99)},
        worst=max(times), lag=max(s["lag_ms"] for s in samples),
        over200=sum(t > 200 for t in times), over350=sum(t > 350 for t in times),
        slow_with_probe=sum(s["ms"] > 200 and s["events"]["TCPLossProbes"] > 0
                            for s in samples),
        **{key: sum(s["events"][key] for s in samples) for key in EVENTS},
    )


def verify(rows, direction):
    check(direction in ("up", "down") and len(rows) == 6, "need six directional runs")
    grouped = {0: [], 60000: []}
    runs = []
    for row, seed, arm in zip(rows, (17, 17, 43, 43, 77, 77), (0, 1, 1, 0, 0, 1)):
        floor = arm * 60000
        check((row["direction"], row["seed"], row["floor_us"]) ==
              (direction, seed, floor), "unexpected A/B order")
        check(row["early"] is True and row["frequency"] == 4 and row["mux"] == 1
              and row["edge_loss"] == "3%" and row["throttles"] == 0
              and row["hz"] == 100, "unexpected workload or throttling")
        samples = row["samples"]
        check(len(samples) == 108, "incomplete run")
        for seq, s in enumerate(samples, 1):
            check(s["seq"] == seq and s["carriers"] == [1], "discontinuity")
            check(math.isfinite(s["ms"]) and s["ms"] > 0 and
                  math.isfinite(s["lag_ms"]) and s["lag_ms"] >= 0, "invalid timing")
            check(all(type(s["events"][k]) is int and s["events"][k] >= 0
                      for k in EVENTS), "bad event counter")
            for side in ("up", "down"):
                timer, = s["timers"][side]
                check(type(timer) is int and timer > 0, "invalid RTO")
        warm = samples[8:]
        timers = {side: statistics.median(s["timers"][side][0] for s in warm)*10
                  for side in ("up", "down")}
        for side, ms in timers.items():
            check((ms < 200) == (side == direction and arm == 1), "unexpected RTO scope")
        start, end = row["resources"]
        names = ("client", "nginx", "core")
        check(all(end[n]["cpu"] >= start[n]["cpu"] >= 0 and end[n]["rss_kib"] > 0
                  for n in names), "invalid resources")
        runs.append(dict(seed=seed, floor_us=floor, timer_ms=timers,
                         cpu_s=round(sum(end[n]["cpu"]-start[n]["cpu"] for n in names), 3),
                         end_rss_kib=sum(end[n]["rss_kib"] for n in names),
                         **summarize(warm)))
        grouped[floor].extend(warm)
    return dict(direction=direction, runs=runs,
                pooled={key: summarize(v) for key, v in grouped.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("direction", choices=("up", "down"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    data = [json.loads(line) for line in args.path.read_text().splitlines()]
    print(json.dumps(verify(data, args.direction), indent=2))
