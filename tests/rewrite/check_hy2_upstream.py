"""Measure dispatch-time queue occupancy and upload response across FIFO limits."""
import argparse
import json
from pathlib import Path

from check_hy2_rebound_soak import serial
from check_hy2_scoped_soak import check, latency, number, require, stats, timing_ok

LIMITS = (105, 50, 25)


STREAMS = (8192, 768, 640)
GROWTH = {"default": (8192,8192), "capped": (640,1024), "auto": (640,8192)}


def order(levels=LIMITS):
    return [n for i in range(3) for n in levels[i:]+levels[:i]]


def samples(windows, indices):
    probes = [(w["probes"][i+40], w["queues"][i+40]) for w in windows for i in indices]
    return dict(latency=latency([d+t for (d,t,n),_ in probes if n]),
                failures=sum(n == 0 for (_,_,n),_ in probes),
                up=latency([q[0] for _,q in probes]), down=latency([q[1] for _,q in probes]),
                observations=[[q[0],q[1],round(d+t,3) if n else None] for (d,t,n),q in probes])


RTT_ARMS = {"default":(8192,8192), "adaptive":(640,8192), "auto":(640,8192)}


RATE_ARMS = {"default":(8192,8192), "adaptive":(640,8192), "measured":(384,8192)}


SPLIT_ARMS = {"same":(640,8192), "adaptive":(640,8192), "measured":(384,8192)}


BURST_ARMS = {"default":(8192,8192), "burst":(384,8192), "measured":(384,8192)}
HINT_ARMS = {"default":(8192,8192), "burst":(384,8192), "hint":(384,8192)}
CREDIT_WINDOWS = {**RTT_ARMS, **SPLIT_ARMS, **BURST_ARMS, **HINT_ARMS}


def validate_hint(w, arm, next_rate):
    require(w["link_rate"] == (next_rate if w["index"] else 80))
    rows = w["hints"]
    if arm != "hint" or not w["index"]:
        require(rows == [])
        return
    require(len(rows) == 1 and len(rows[0]) == 5)
    require(all(type(n) is int and n > 0 for n in rows[0]))
    stream, age, cached, observed, seed = rows[0]
    require(stream == w["credit"][0][1] and age <= 35_000_000_000)
    require(cached > 384*1024 and seed == min(cached,observed,2<<20))


def validate_credit(w, arm):
    size = CREDIT_WINDOWS[arm][0]*1024
    offset, read, last = size, 0, 10
    growth = []
    events = w["credit"]
    require(events and len({e[1] for e in events}) == 1)
    for stamp, stream, total, old, new, grant, base, smooth in events:
        require(number(stamp,last) and stamp <= 10+w["up"]+.1)
        require(all(type(n) is int and n >= 0 for n in (stream,total,old,new,grant,base,smooth)))
        require(old == size and old <= new <= min(2*old,8<<20))
        require(total > read and grant == total+new and grant > offset)
        require(base > 0 and smooth > 0)
        if new > old:
            expected = min(2*old,8<<20)
            if arm == "adaptive" and base < 2000000000:
                expected = min(expected,max(old,base*7500000//1000000000))
            # Logged time is sampled after the QUIC decision. For measured
            # growth verify invariants, not an estimate from rounded timestamps.
            if arm not in ("measured","same","burst","hint"):
                require(new == expected)
            growth.append([round(stamp-10,6),total,new,base,smooth])
        size, offset, read, last = new, grant, total, stamp
    require(offset >= 12*2**20)
    return dict(updates=len(events),growth=growth,final=size)


def verify(data, *, stream_rtt=None, growth=False, adaptive=False, rate=None, split=False, burst=False, next_rate=None):
    require(len(data) == 9)
    hashes = data[0][0]["hashes"]
    traces = {k:set() for k in ("marks","sent","received")}
    require(not growth or stream_rtt is not None)
    require(not adaptive or (not growth and stream_rtt is not None))
    matrix = RTT_ARMS if adaptive else GROWTH
    require(not burst or (rate is not None and not split))
    require(not split or rate == 40)
    if next_rate is not None:
        require(rate == 80 and not burst and not split and next_rate in (20,40,80))
    if rate is not None:
        require(adaptive and stream_rtt == 100 and rate in (20,40,80))
        matrix = BURST_ARMS if burst else SPLIT_ARMS if split else RATE_ARMS
        if next_rate is not None:
            matrix = HINT_ARMS
    levels = tuple(matrix) if adaptive or growth else STREAMS if stream_rtt is not None else LIMITS
    groups = {n:[] for n in levels}
    for run, level in zip(data, order(levels), strict=True):
        limit = 105 if stream_rtt is not None else level
        head = run[0]
        require(head["hashes"] == hashes and head["rtt_ms"] == (stream_rtt or 100))
        require(head.get("upstream_mbps",40) == (rate or 40))
        if rate is not None:
            require(head.get("upstream_mbps") == rate)
        require(head.get("next_rate") == next_rate)
        if adaptive:
            require(head["credit_mode"] == {"adaptive":"rtt","measured":"measured","same":"measured","burst":"burst","hint":"hint"}.get(level,"trace"))
        else:
            require("credit_mode" not in head)
        if growth or adaptive:
            expected = matrix[level]
            require((head.get("stream_kib"), head.get("max_kib")) == expected)
        else:
            require("max_kib" not in head)
            require(head.get("stream_kib") == (level if stream_rtt is not None else None))
        require(head["upload_offset"] == 10 and head["upstream_ms"] == limit)
        windows = check(run, "bounded", 2)
        for w in windows:
            if adaptive:
                w["credit_summary"] = validate_credit(w,level)
            if next_rate is not None:
                validate_hint(w,level,next_rate)
            require(len(w["queues"]) == 60)
            for up, down in w["queues"]:
                require(number(up) and number(down) and up <= limit and down <= 105)
            for key, seen in traces.items():
                values = tuple(w[key])
                require(values not in seen)
                seen.add(values)
        groups[level].extend(windows)
    return groups


def upload_intervals(w):
    """Elapsed ms to 1 MiB, next 11 MiB, and receipt of the exit ACK."""
    received = w["received"]
    return [round(seconds*1000, 3) for seconds in (
        received[16], received[-1]-received[16], w["up"]-received[-1])]


def compare(data, *, stream_rtt=None, growth=False, adaptive=False, rate=None, split=False, burst=False, next_rate=None):
    groups = verify(data, stream_rtt=stream_rtt, growth=growth, adaptive=adaptive, rate=rate, split=split, burst=burst, next_rate=next_rate)
    result = {}
    for phase in (0,1):
        # One prefix for all nine uploads in this phase.
        runs = [w for group in groups.values() for w in group[phase::2]]
        end = min(w["up"] for w in runs)
        n = next((i for i in range(20) if any(i*.25+w["probes"][40+i][0]/1000 >= end
                                             for w in runs)),20)
        require(n >= 6)
        result[phase] = {}
        for limit, windows in groups.items():
            ws = windows[phase::2]
            result[phase][limit] = dict(
                timing=[timing_ok(w) for w in ws], full=stats(ws),
                upload_s=[round(w["up"],4) for w in ws],
                overflow=[w["drops"][0] for w in ws],
                common_count=n, active=samples(ws,range(n)),
                early=samples(ws,range(3,6)), at_2500=samples(ws,[10]) if n>=11 else None)
            if adaptive:
                result[phase][limit]["credit"] = [w["credit_summary"] for w in ws]
            if next_rate is not None:
                result[phase][limit]["hints"] = [w["hints"] for w in ws]
            if rate is not None:
                result[phase][limit]["upload_intervals_ms"] = [upload_intervals(w) for w in ws]
            if stream_rtt is not None:
                result[phase][limit]["by_run"] = [
                    samples([w],range(n))["latency"] for w in ws
                ]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs=9, type=Path)
    parser.add_argument("--stream-rtt", type=int, choices=(40,100,160))
    parser.add_argument("--growth", action="store_true")
    parser.add_argument("--adaptive", action="store_true")
    parser.add_argument("--rate",type=int,choices=(20,40,80))
    parser.add_argument("--split",action="store_true")
    parser.add_argument("--burst",action="store_true")
    parser.add_argument("--next-rate",type=int,choices=(20,40,80))
    args = parser.parse_args()
    print(json.dumps(compare([serial(p) for p in args.logs], stream_rtt=args.stream_rtt, growth=args.growth, adaptive=args.adaptive,rate=args.rate,split=args.split,burst=args.burst,next_rate=args.next_rate),indent=2))
