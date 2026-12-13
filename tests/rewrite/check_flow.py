"""Verify equal-volume, bidirectional Hysteria2 payload trials."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_native import latency, resources
from check_rto import check

ORDER = (1, 4, 4, 1, 1, 4)
CHAIN_ORDER = ("stock", "warm", "warm", "stock", "stock", "warm")
VOLUME = 4*1024**2
LONG_VOLUME = 64*1024**2
CC_ORDER = (60, 0, 0, 60, 60, 0)
TICK = 250_000_000


def event(record, width, op, chain=False, sustained=False, *, offset=0, delay=0):
    volume = LONG_VOLUME if sustained else VOLUME
    size = 256//width + 3 if sustained else (10 if chain else 7)
    streams = record["streams"]
    beats = record["beats"]
    check(record["op"] == op and len(beats) == 80 and len(streams) == width,
          "incomplete phase")
    for times in streams:
        check(len(times) == size and all(type(t) is int for t in times)
              and offset <= times[0] < offset+100_000_000 and times[-1] < 20_000_000_000
              and all(b > a for a, b in zip(times, times[1:])), "bad payload milestones")
    extra = {}
    if delay:
        check(op == "u" and sustained and not chain and width == 1 and delay == offset,
              "invalid delayed upload")
        extra.update(upload_shift_s=delay//10**9)
    if chain:
        t, = streams
        extra.update(prerequisite_ms=[round((t[i+1]-t[i])/1e6, 3) for i in range(2)],
                     data_mbps=round(8*volume*1000/(t[-1]-t[3]), 3),
                     data_first_ms=round((t[4]-t[3])/1e6, 3))
        streams = [t[3:]]
    end = max(s[-1] for s in streams)
    first = min(s[1] for s in streams)
    payload_end = max(s[-2] for s in streams)
    if sustained:
        # Aggregate in completion order, even when streams progress unevenly.
        chunks = sorted(t for stream in streams for t in stream[2:-1])
        boundaries = chunks[63::64]
        left, right = boundaries[0], boundaries[2]
        extra.update(middle_mbps=round(4*volume*1000/(right-left), 3),
                     middle_ms=[round((b-a)/1e6, 3) for a, b in beats if left <= a < right],
                     max_gap_ms=round(max(b-a for a, b in zip([first]+chunks, chunks))/1e6, 3))
    else:
        # Faster streams may already be ahead at these per-stream boundaries.
        boundaries = [max(s[i] for s in streams) for i in range(2, 6)]
    active, idle, scheduled = [], [], []
    previous = 0
    for i, (start, finish) in enumerate(beats):
        due = i*TICK
        check(type(start) is int and type(finish) is int and previous <= start
              and due <= start < finish < 20_000_000_000, "bad heartbeat sequence")
        previous = finish
        (active if delay <= start < end else idle).append(round((finish-start)/1e6, 3))
        scheduled.append(round((finish-due)/1e6, 3))
    check(active and idle, "missing active or idle probes")
    return dict(**extra, mbps=round(8*volume*1000/(end-delay), 3), elapsed_ms=round((end-delay)/1e6, 3),
                first_ms=round((first-delay)/1e6, 3), last_first_ms=round((max(s[1] for s in streams)-delay)/1e6, 3),
                receive_mbps=round(8*volume*1000/(payload_end-first), 3),
                quarters_ms=[round((t-first)/1e6, 3) for t in boundaries],
                tail_ms=round((end-payload_end)/1e6, 3),
                active_ms=active, idle_ms=latency(idle), scheduled_ms=latency(scheduled),
                max_beat_ms=max(active+idle), slow=sum(t > 200 for t in active+idle))


def reserve(row, arm, digest, *, requests=7, group="recovery", exit_rtt=40):
    out = row["outbound"]
    warm = arm == "warm"
    check(out["digest"] == digest and out["layer"] == "hysteria" and not out["direct"]
          and out["brutal_mbps"] == 60 and out["exit_rtt_ms"] == exit_rtt and out["soak"] == 0
          and out["reserve"] == arm
          and out["meter"] == ("mapped" if warm else "stock")
          and out.get("group") == (group if warm else None), "bad chain profile")
    stats = out["stats"]
    if warm:
        check(set(stats) == {"hit", "miss", "stale", "prepared", "failed", "cut"}
              and all(type(n) is int and n >= 0 for n in stats.values())
              and stats["hit"] + stats["miss"] == requests and stats["cut"] == stats["failed"] == 0
              and stats["prepared"] == stats["hit"] + stats["stale"], "invalid reserve accounting")
    else:
        check(stats == {}, "unexpected reserve")
    check(row["accepts"] == requests+stats.get("stale", 0), "unexpected dials")
    return dict(policy=out["reserve"], stats=stats, accepts=row["accepts"])


def summarize(group):
    summary = dict(cpu_s=median(r["usage"]["total_cpu_s"] for r in group),
                   peak_mib=max(r["usage"]["sampled_peak_mib"] for r in group))
    for op in "du":
        beats = [t for r in group for t in r[op]["active_ms"]]
        summary[op] = dict(active=len(beats), echo_ms=latency(beats), worst_ms=max(beats),
                           **{k: median(r[op][k] for r in group) for k in
                              ("mbps", "middle_mbps", "first_ms", "elapsed_ms")})
    if "queues" in group[0]:
        summary["drops"] = {key: sum(r["queues"][key]["drops"] for r in group)
                            for key in ("20:", "40:")}
    return summary


def trial(row, loss, mode, width, rate, exit_rtt=40, digest=None, arm=None, *, shared=False, download_offset=0):
    shift = row.get("upload_shift_s", 0)
    check(type(shift) is int and (shift == 0 or (
        shift in (3, 7) and row.get("client") == "mihomo" and row.get("core_build") is True
        and mode == "cap" and loss == "0.25%" and not shared)), "invalid upload timing")
    delay = shift*10**9
    chain = digest is not None
    sustained = mode != "short"
    volume = LONG_VOLUME if sustained else VOLUME
    check(("outbound" in row) == chain, "wrong workload")
    extra = reserve(row, arm, digest) if chain else {}
    check(all(type(row[k]) is int for k in ("rate", "width", "bytes_per_stream", "throttles"))
          and row["layer"] == "hysteria" and row["rate"] == rate and row["loss"] == loss
          and row["exit_rtt_ms"] == exit_rtt and row["width"] == width
          and row["bytes_per_stream"]*width == volume and row["throttles"] == 0
          and 40*10**9 <= row["elapsed_ns"] < 41*10**9 and len(row["events"]) == 2
          and type(row["packets"]) is int and row["packets"] > 0, "wrong profile")
    names = ("client", "core", "peer") if shared else ("client", "core")
    usage = resources(row["resources"], 14, interval=1, names=names)
    if sustained:
        extra.update(rate=rate, congestion="force-brutal" if rate else "bbr", volume=volume)
    if mode in ("cap", "paced"):
        queues = row["queues"]
        check(row["cap_mbps"] == 100 and set(queues) == {"20:", "40:"}, "missing access queues")
        for q in queues.values():
            check(all(type(q[k]) is int and q[k] >= 0 for k in ("packets", "drops", "bytes"))
                  and q["bytes"] >= volume and q["packets"] > 0, "bad queue counters")
        extra.update(cap_mbps=100, queues=queues)
    else:
        check("cap_mbps" not in row and "queues" not in row, "unexpected access cap")
    return dict(**extra, width=width, usage=usage, packets=row["packets"],
                **{op: event(r, width, op, chain, sustained, offset=download_offset if op == "d" else delay,
                             delay=delay if op == "u" else 0)
                   for op, r in zip("du", row["events"])})


def compare(rows, loss, digest=None, exit_rtt=40, mode="short", *, controller=False, baseline="stock"):
    check(baseline == "stock" or (baseline == "rapid" and controller in ("credit", "carry", "pulse"))
          or (baseline == "credit" and controller == "carry")
          or (baseline == "bounded" and controller in ("ceiling", "lift")), "wrong baseline")
    check(not controller or mode == "cap", "pacing trial must be capped")
    check(mode in ("short", "long", "cc", "cap", "paced"), "unknown comparison")
    sustained = mode != "short"
    check(not sustained or (digest is None and exit_rtt == 40), "bad long comparison")
    check(loss in ("0%", "0.25%") and len(rows) == 6, "expected three pairs")
    results = []
    chain = digest is not None
    check(exit_rtt == 40 or (exit_rtt == 20 and not chain and loss == "0%"), "unknown exit profile")
    if chain:
        check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "bad digest")
    cc = mode in ("cc", "cap", "paced")
    order = CHAIN_ORDER if chain else (CC_ORDER if cc else ORDER)
    if mode == "paced":
        order = (60, 85, 85, 60, 60, 85)
    if controller:
        candidate = "adaptive" if controller is True else controller
        check(candidate in ("adaptive", "flight", "rapid", "credit", "carry", "pulse", "bounded", "ceiling", "lift")
              and (candidate not in ("ceiling", "lift") or baseline == "bounded"), "unknown controller")
        order = (baseline, candidate, candidate, baseline, baseline, candidate)
    for row, arm in zip(rows, order):
        width = 1 if chain or cc else arm
        rate = arm if cc and not controller else 60
        if controller:
            check(row["control"] == arm, "wrong pacing order")
        else:
            check("control" not in row and "changes" not in row, "unexpected controller")
        results.append(trial(row, loss, mode, width, rate, exit_rtt, digest, arm))
    pairs = []
    for i in range(0, 6, 2):
        arms = dict(zip(order[i:i+2], results[i:i+2]))
        base, candidate = order[:2]
        pairs.append({op: round(100*(arms[candidate][op]["mbps"]/arms[base][op]["mbps"]-1), 2)
                      for op in "du"})
        if sustained:
            for op in "du":
                pairs[-1]["middle_"+op] = round(100*(
                    arms[candidate][op]["middle_mbps"]/arms[base][op]["middle_mbps"]-1), 2)
    report = dict(loss=loss, exit_rtt_ms=exit_rtt, results=results, gain_pct=pairs)
    if sustained:
        report.update(mode=mode, arms=[summarize([r for r, value in zip(results, order) if value == arm])
                                       for arm in order[:2]])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("loss", choices=("0%", "0.25%"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--digest")
    parser.add_argument("--exit-rtt", type=int, choices=(20, 40), default=40)
    parser.add_argument("--mode", choices=("short", "long", "cc", "cap", "paced"), default="short")
    args = parser.parse_args()
    print(json.dumps(compare([json.loads(s) for s in args.path.read_text().splitlines()],
                             args.loss, args.digest, args.exit_rtt, args.mode), indent=2))
