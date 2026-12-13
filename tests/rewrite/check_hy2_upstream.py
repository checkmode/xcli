"""Measure dispatch-time queue occupancy and upload response across FIFO limits."""
import argparse
import json
from pathlib import Path

from check_hy2_rebound_soak import serial
from check_hy2_scoped_soak import check, latency, number, require, stats, timing_ok

LIMITS = (105, 50, 25)


def order():
    return [n for i in range(3) for n in LIMITS[i:]+LIMITS[:i]]


def samples(windows, indices):
    probes = [(w["probes"][i+40], w["queues"][i+40]) for w in windows for i in indices]
    return dict(latency=latency([d+t for (d,t,n),_ in probes if n]),
                failures=sum(n == 0 for (_,_,n),_ in probes),
                up=latency([q[0] for _,q in probes]), down=latency([q[1] for _,q in probes]),
                observations=[[q[0],q[1],round(d+t,3) if n else None] for (d,t,n),q in probes])


def verify(data):
    require(len(data) == 9)
    hashes = data[0][0]["hashes"]
    traces = {k:set() for k in ("marks","sent","received")}
    groups = {n:[] for n in LIMITS}
    for run, limit in zip(data, order(), strict=True):
        head = run[0]
        require(head["hashes"] == hashes and head["rtt_ms"] == 100)
        require(head["upload_offset"] == 10 and head["upstream_ms"] == limit)
        windows = check(run, "bounded", 2)
        for w in windows:
            require(len(w["queues"]) == 60)
            for up, down in w["queues"]:
                require(number(up) and number(down) and up <= limit and down <= 105)
            for key, seen in traces.items():
                values = tuple(w[key])
                require(values not in seen)
                seen.add(values)
        groups[limit].extend(windows)
    return groups


def compare(data):
    groups = verify(data)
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
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs=9, type=Path)
    print(json.dumps(compare([serial(p) for p in parser.parse_args().logs]),indent=2))
