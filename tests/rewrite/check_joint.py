"""Validate ingress and fixed-exit preparation in the same Hysteria2 process."""
import argparse
import json
from pathlib import Path

from check_native import latency, resources
from check_rto import check

CADENCE = ("rhythm", "silent", "broken")
ORDER = "base ingress both exit exit both ingress base ingress exit base both".split()
BOUNDARY = "both eager eager both both eager".split()
FEEDBACK = "both eager observed eager observed both observed both eager".split()
PROFILES = ("periodic", "sparse", "double")
RECOVERY_ORDER = "observed recovery recovery observed observed recovery".split()
RECOVERY = {"peer": ("peer",), "repair": ("failure", "late"), "spacing": ("quiet", "regular", "resume")}
READY = 120_000_000


def trial(row, mode, arm, digest):
    if mode in CADENCE:
        from demand_schedule import cadence_offsets
        offsets = cadence_offsets(mode)
    long_run = mode == "long"
    repair = mode in RECOVERY["repair"]
    count = 7200 if long_run else (48 if mode in ("cut", "peer") or repair else 20)
    max_lag = 100_000_000 if long_run else 10_000_000
    width = 2 if mode in ("pairs", "double") else 4
    spacing = 400_000_000 if mode in ("sparse", "quiet") else 250_000_000
    if mode == "peer":
        spacing = 255_000_000
    lead = arm in ("ingress", "both", "eager", "observed", "cut", "recovery", "join", "cadence")
    warm = arm in ("exit", "both", "eager", "observed", "cut", "recovery", "join", "cadence")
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
    group = arm if arm in ("eager", "observed", "recovery", "join", "cadence") else ("adaptive" if warm else None)
    if arm == "cut":
        group = "observed"
    reserve = "cut" if arm == "cut" or repair else ("warm" if warm else "stock")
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
        if reserve == "cut":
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
    hit_ids = []
    for i, sample in enumerate(samples):
        times = sample["offsets_ns"]
        check(len(times) == 7 and all(type(t) is int for t in times), "missing timestamp")
        due, start, opened, handler, reply, payload, end = times
        expected = (i//width)*width*spacing
        if mode in CADENCE:
            expected = offsets[i]*1_000_000
        if mode == "late" and i >= 40:
            expected += 20_000_000
        if mode == "resume":
            expected = (0, 1600, 3200, 4220, 5240)[i//4]*1_000_000
        check(sample["seq"] == i+1 and due == expected
              and due <= start <= due+max_lag and start < opened < reply < payload < end
              and end < due+width*spacing and 0 < handler < reply,
              "invalid exchange")
        # A reserved socket can enter the handler before this request exists.
        # At 40 + 40 ms RTT, a fresh dial enters the handler about 80 ms
        # after local open. Joining at +65 ms leaves roughly 15 ms instead.
        hit = handler < opened
        if mode in CADENCE:
            delta = handler-opened
            check(delta < 30_000_000 or delta >= 70_000_000, "ambiguous exit timing")
            hit = delta < 30_000_000
        if hit:
            check(warm and due > 0, "impossible early handler")
            hit_ids.append(i+1)
        handlers.append(handler+READY)
        duration.append(round((end-start)/1e6, 6))
        scheduled.append(round((end-due+(READY if i < width else 0))/1e6, 6))
    prepared = len(hit_ids)
    check(prepared == counts.get("hit", 0), "handler times disagree with reserve")
    check(accepts[0] >= READY+min(s["offsets_ns"][2] for s in samples[:width])
          and all(a <= h for a, h in zip(accepts, sorted(handlers))), "premature exit or missing accept")
    snapshots = 361 if long_run else count//4+1
    check(len(row["resources"]) == snapshots, "missing resource data")
    usage = resources(row["resources"]+[row["drained"]], snapshots, interval=1, names=("client", "core"))
    extra = {}
    if mode in CADENCE:
        extra.update(request_ms=duration, stale=counts["stale"],
                     hit_ids=hit_ids)
        if mode == "broken":
            closes = row["peer_closes_ns"]
            check(len(closes) == int(arm == "cadence") <= counts["stale"]
                  and all(type(t) is int and 3_440_000_000 <= t < samples[9]["offsets_ns"][1]
                          for t in closes) and 10 not in extra["hit_ids"], "invalid idle closure")
            extra["peer_closes"] = len(closes)
    if repair or mode in RECOVERY["spacing"] or mode == "peer":
        extra["bursts"] = [dict(ms=latency(duration[i:i+4]),
                                slow=sum(t > 200 for t in duration[i:i+4]),
                                hits=sum(s["offsets_ns"][3] < s["offsets_ns"][2] for s in samples[i:i+4]))
                           for i in range(0, count, 4)]
        if mode == "peer":
            closes = row["peer_closes_ns"]
            check(len(closes) >= 4 and len(closes) <= counts["stale"] and closes == sorted(closes)
                  and all(type(t) is int and 2_250_000_000 <= t < 8_250_000_000 for t in closes),
                  "missing peer closures")
            extra["peer_closes"] = len(closes)
            extra["post_fault"] = latency(duration[32:])
        if repair:
            check(counts["cut"] == 4 and all(b["hits"] == 4 for b in extra["bursts"][1:10])
                  and extra["bursts"][10]["hits"] == 0, "unmatched failure exposure")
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
    if mode in ("join-spacing", "join-peer"):
        shapes = RECOVERY[mode[5:]]
        check(len(rows) == len(shapes)*6 and len(digest) == 64 and
              all(c in "0123456789abcdef" for c in digest), "invalid pending comparison")
        order = "recovery join join recovery recovery join".split()
        return {key: [trial(row, key, arm, digest)
                      for row, arm in zip(rows[i*6:i*6+6], order)]
                for i, key in enumerate(shapes)}
    order = BOUNDARY if mode == "boundary" else ORDER
    if mode == "cut":
        order = ("observed", "cut", "cut", "observed", "observed", "cut")
    if mode == "long":
        order = ("both", "observed")
    if mode == "feedback":
        order = FEEDBACK * len(PROFILES)
    if mode in CADENCE:
        order = "join cadence cadence join join cadence".split()
    if mode in RECOVERY:
        order = RECOVERY_ORDER * len(RECOVERY[mode])
    check(mode in CADENCE + ("pairs", "quads", "boundary", "feedback", "long", "cut", "repair", "spacing", "peer") and len(rows) == len(order)
          and len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "incomplete comparison")
    if mode in RECOVERY:
        return {key: [trial(row, key, arm, digest)
                      for row, arm in zip(rows[i*6:i*6+6], RECOVERY_ORDER)]
                for i, key in enumerate(RECOVERY[mode])}
    if mode == "feedback":
        return {key: [trial(row, key, arm, digest)
                      for row, arm in zip(rows[i*9:i*9+9], FEEDBACK)]
                for i, key in enumerate(PROFILES)}
    return [trial(r, mode, arm, digest) for r, arm in zip(rows, order)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=CADENCE + ("join-spacing", "join-peer", "pairs", "quads", "boundary", "feedback", "long", "cut", "repair", "spacing", "peer"))
    parser.add_argument("digest")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    rows = [json.loads(s) for path in args.files for s in path.read_text().splitlines()]
    print(json.dumps(compare(rows, args.mode, args.digest), indent=2))
