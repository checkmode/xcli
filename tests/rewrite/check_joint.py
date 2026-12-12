"""Validate ingress and fixed-exit preparation in the same Hysteria2 process."""
import argparse
import json
from pathlib import Path

from check_native import latency, resources
from check_rto import check

ORDER = "base ingress both exit exit both ingress base ingress exit base both".split()
BOUNDARY = "both eager eager both both eager".split()
FEEDBACK = "both eager observed eager observed both observed both eager".split()
PROFILES = ("periodic", "sparse", "double")
READY = 120_000_000


def trial(row, mode, arm, digest):
    long_run = mode == "long"
    count = 7200 if long_run else (48 if mode == "cut" else 20)
    max_lag = 100_000_000 if long_run else 10_000_000
    width = 2 if mode in ("pairs", "double") else 4
    spacing = 400_000_000 if mode == "sparse" else 250_000_000
    lead = arm in ("ingress", "both", "eager", "observed", "cut")
    warm = arm in ("exit", "both", "eager", "observed", "cut")
    check(row["joint"] == mode and row["lead"] == ("120" if lead else "none")
          and row["ready_ns"] == READY and row["exit"] == "socks"
          and row["layer"] == "hysteria" and row["rate"] == 60 and row["loss"] == "0%"
          and row["access_rtt_ms"] == row["exit_rtt_ms"] == 40 and row["throttles"] == 0,
          "incorrect joint trial")
    probe = row["probe_ns"]
    if lead:
        check(len(probe) == 3 and all(type(t) is int for t in probe)
              and 0 <= probe[0] <= 10_000_000 and probe[0] < probe[1] < probe[2] < 1_000_000_000,
              "bad ingress signal")
    else:
        check(probe == [], "unexpected probe")
    out = row["outbound"]
    group = arm if arm in ("eager", "observed") else ("adaptive" if warm else None)
    if arm == "cut":
        group = "observed"
    reserve = "cut" if arm == "cut" else ("warm" if warm else "stock")
    check(out["digest"] == digest and out["reserve"] == reserve
          and out.get("group") == group and out["meter"] == ("mapped" if warm else "stock")
          and out["layer"] == "hysteria" and out["direct"] is False and out["soak"] == (1800 if long_run else 0)
          and out["exit_rtt_ms"] == 40 and out["brutal_mbps"] == 60, "wrong outbound")
    counts = out["stats"]
    if warm:
        check(set(counts) == {"hit", "miss", "failed", "stale", "prepared", "cut"}
              and all(type(n) is int and n >= 0 for n in counts.values())
              and counts["hit"]+counts["miss"] == count and counts["failed"] == 0
              and counts["prepared"] == counts["hit"]+counts["stale"], "reserve did not drain")
        if arm == "cut":
            check(0 < counts["cut"] <= counts["stale"] and
                  0 <= counts["prepared"]-10*counts["cut"] <= 36, "missing per-slot cuts")
        else:
            check(counts["cut"] == 0, "unexpected cut")
    else:
        check(counts == {}, "control prepared a socket")
    accepts = row["exit_accept_ns"]
    samples = row["samples"]
    check(len(samples) == count and len(accepts) == count+counts.get("stale", 0)
          and all(type(t) is int for t in accepts) and accepts == sorted(accepts), "bad exit count")
    duration, scheduled, handlers = [], [], []
    prepared = 0
    for i, sample in enumerate(samples):
        times = sample["offsets_ns"]
        check(len(times) == 7 and all(type(t) is int for t in times), "missing timestamp")
        due, start, opened, handler, reply, payload, end = times
        check(sample["seq"] == i+1 and due == (i//width)*width*spacing
              and due <= start <= due+max_lag and start < opened < reply < payload < end
              and end < due+width*spacing and 0 < handler < reply,
              "invalid exchange")
        # A reserved socket can enter the handler before this request exists.
        if handler < opened:
            check(warm and i >= width, "impossible early handler")
            prepared += 1
        handlers.append(handler+READY)
        duration.append(round((end-start)/1e6, 6))
        scheduled.append(round((end-due+(READY if i < width else 0))/1e6, 6))
    check(prepared == counts.get("hit", 0), "handler times disagree with reserve")
    check(accepts[0] >= READY+min(s["offsets_ns"][2] for s in samples[:width])
          and all(a <= h for a, h in zip(accepts, sorted(handlers))), "premature exit or missing accept")
    snapshots = 361 if long_run else count//4+1
    check(len(row["resources"]) == snapshots, "missing resource data")
    usage = resources(row["resources"]+[row["drained"]], snapshots, interval=1, names=("client", "core"))
    extra = {}
    if long_run:
        beats = row["heartbeat_ms"]
        check(len(beats) == 1800 and all(0 < t < 1000 for t in beats)
              and 1800*10**9 <= row["elapsed_ns"] < 1801*10**9, "incomplete sustained run")
        extra.update(heartbeat=latency(beats), max_heartbeat=max(beats), overall=latency(duration),
                     scheduled=latency(scheduled), max_lag_ms=max(
                         (s["offsets_ns"][1]-s["offsets_ns"][0])/1e6 for s in samples),
                     windows=[latency(duration[i:i+1200]) for i in range(0, count, 1200)])
    return dict(**extra, arm=arm, hits=prepared, cuts=counts.get("cut", 0), dials=len(accepts), usage=usage,
                signal=latency(scheduled[:width]), first=latency(duration[:width]),
                repeat=latency(duration[width:]), repeat_schedule=latency(scheduled[width:]),
                repeat_slow=sum(x > 200 for x in duration[width:]),
                mean_ms=round(sum(duration)/count, 3))


def compare(rows, mode, digest):
    order = BOUNDARY if mode == "boundary" else ORDER
    if mode == "cut":
        order = ("observed", "cut", "cut", "observed", "observed", "cut")
    if mode == "long":
        order = ("both", "observed")
    if mode == "feedback":
        order = FEEDBACK * len(PROFILES)
    check(mode in ("pairs", "quads", "boundary", "feedback", "long", "cut") and len(rows) == len(order)
          and len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "incomplete comparison")
    if mode == "feedback":
        return {key: [trial(row, key, arm, digest)
                      for row, arm in zip(rows[i*9:i*9+9], FEEDBACK)]
                for i, key in enumerate(PROFILES)}
    return [trial(r, mode, arm, digest) for r, arm in zip(rows, order)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("pairs", "quads", "boundary", "feedback", "long", "cut"))
    parser.add_argument("digest")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    rows = [json.loads(s) for path in args.files for s in path.read_text().splitlines()]
    print(json.dumps(compare(rows, args.mode, args.digest), indent=2))
