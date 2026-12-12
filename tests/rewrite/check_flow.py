"""Verify equal-volume, bidirectional Hysteria2 payload trials."""
import argparse
import json
from pathlib import Path

from check_native import latency, resources
from check_rto import check

ORDER = (1, 4, 4, 1, 1, 4)
CHAIN_ORDER = ("stock", "warm", "warm", "stock", "stock", "warm")
VOLUME = 4*1024**2
TICK = 250_000_000


def event(record, width, op, chain=False):
    streams = record["streams"]
    beats = record["beats"]
    check(record["op"] == op and len(beats) == 80 and len(streams) == width,
          "incomplete phase")
    for times in streams:
        check(len(times) == (10 if chain else 7) and all(type(t) is int for t in times)
              and 0 <= times[0] < 100_000_000 and times[-1] < 20_000_000_000
              and all(b > a for a, b in zip(times, times[1:])), "bad payload milestones")
    extra = {}
    if chain:
        t, = streams
        extra.update(prerequisite_ms=[round((t[i+1]-t[i])/1e6, 3) for i in range(2)],
                     data_mbps=round(8*VOLUME*1000/(t[-1]-t[3]), 3),
                     data_first_ms=round((t[4]-t[3])/1e6, 3))
        streams = [t[3:]]
    end = max(s[-1] for s in streams)
    first = min(s[1] for s in streams)
    payload_end = max(s[-2] for s in streams)
    # A boundary is complete when every stream has crossed it.
    # Faster streams may already be ahead, so these are timestamps,
    # not rates for equal-sized aggregate chunks.
    boundaries = [max(s[i] for s in streams) for i in range(2, 6)]
    active, idle, scheduled = [], [], []
    previous = 0
    for i, (start, finish) in enumerate(beats):
        due = i*TICK
        check(type(start) is int and type(finish) is int and previous <= start
              and due <= start < finish < 20_000_000_000, "bad heartbeat sequence")
        previous = finish
        (active if start < end else idle).append(round((finish-start)/1e6, 3))
        scheduled.append(round((finish-due)/1e6, 3))
    check(active and idle, "missing active or idle probes")
    return dict(**extra, mbps=round(8*VOLUME*1000/end, 3), elapsed_ms=round(end/1e6, 3),
                first_ms=round(first/1e6, 3), last_first_ms=round(max(s[1] for s in streams)/1e6, 3),
                receive_mbps=round(8*VOLUME*1000/(payload_end-first), 3),
                quarters_ms=[round((t-first)/1e6, 3) for t in boundaries],
                tail_ms=round((end-payload_end)/1e6, 3),
                active_ms=active, idle_ms=latency(idle), scheduled_ms=latency(scheduled),
                max_beat_ms=max(active+idle), slow=sum(t > 200 for t in active+idle))


def reserve(row, arm, digest):
    out = row["outbound"]
    warm = arm == "warm"
    check(out["digest"] == digest and out["layer"] == "hysteria" and not out["direct"]
          and out["brutal_mbps"] == 60 and out["exit_rtt_ms"] == 40 and out["soak"] == 0
          and out["reserve"] == arm
          and out["meter"] == ("mapped" if warm else "stock")
          and out.get("group") == ("recovery" if warm else None), "bad chain profile")
    stats = out["stats"]
    if warm:
        check(set(stats) == {"hit", "miss", "stale", "prepared", "failed", "cut"}
              and all(type(n) is int and n >= 0 for n in stats.values())
              and stats["hit"] + stats["miss"] == 7 and stats["cut"] == stats["failed"] == 0
              and stats["prepared"] == stats["hit"] + stats["stale"], "invalid reserve accounting")
    else:
        check(stats == {}, "unexpected reserve")
    check(row["accepts"] == 7+stats.get("stale", 0), "unexpected dials")
    return dict(policy=out["reserve"], stats=stats, accepts=row["accepts"])


def compare(rows, loss, digest=None, exit_rtt=40):
    check(loss in ("0%", "0.25%") and len(rows) == 6, "expected three pairs")
    results = []
    chain = digest is not None
    check(exit_rtt == 40 or (exit_rtt == 20 and not chain and loss == "0%"), "unknown exit profile")
    if chain:
        check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "bad digest")
    order = CHAIN_ORDER if chain else ORDER
    for row, arm in zip(rows, order):
        width = 1 if chain else arm
        check(("outbound" in row) == chain, "wrong workload")
        extra = reserve(row, arm, digest) if chain else {}
        check(row["layer"] == "hysteria" and row["rate"] == 60 and row["loss"] == loss
              and row["exit_rtt_ms"] == exit_rtt and row["width"] == width
              and row["bytes_per_stream"]*width == VOLUME and row["throttles"] == 0
              and 40*10**9 <= row["elapsed_ns"] < 41*10**9 and len(row["events"]) == 2
              and type(row["packets"]) is int and row["packets"] > 0, "wrong profile")
        usage = resources(row["resources"], 14, interval=1, names=("client", "core"))
        results.append(dict(**extra, width=width, usage=usage, packets=row["packets"],
                            **{op: event(r, width, op, chain) for op, r in zip("du", row["events"])}))
    pairs = []
    for i in range(0, 6, 2):
        arms = dict(zip(order[i:i+2], results[i:i+2]))
        base, candidate = order[:2]
        pairs.append({op: round(100*(arms[candidate][op]["mbps"]/arms[base][op]["mbps"]-1), 2)
                      for op in "du"})
    return dict(loss=loss, exit_rtt_ms=exit_rtt, results=results, gain_pct=pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("loss", choices=("0%", "0.25%"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--digest")
    parser.add_argument("--exit-rtt", type=int, choices=(20, 40), default=40)
    args = parser.parse_args()
    print(json.dumps(compare([json.loads(s) for s in args.path.read_text().splitlines()],
                             args.loss, args.digest, args.exit_rtt), indent=2))
