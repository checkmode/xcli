"""Audit balanced pacing trials and sender bytes over aligned time windows."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_flow import trial, summarize, LONG_VOLUME
from check_wave import check, latency, opens, recovery

MODES = ("grid00", "grid01", "grid10", "grid11")
ORDER = tuple(MODES[int(i)] for i in "0132120323103021")
# Xray infra/conf/transport_method.go Bandwidth.Bps uses binary megabits.
RATE = 60 * 1024**2 // 8


def sender(samples, capped):
    check(len(samples) == 150, "expected 15 seconds of sender data")
    sizes = []
    excess = maximum = 0
    for size, target in samples:
        check(type(size) is int and type(target) is int and size >= 0
              and ((size == target == 0) or (size > 0 and
                   (RATE//10 <= target <= RATE or (not capped and target == RATE*5//4)))),
              "invalid sender sample")
        sizes.append(size)
        excess = max(0, excess+size-RATE//10)
        maximum = max(maximum, excess)
    check(samples[0][1] == RATE, "unexpected configured rate")
    check(sum(sizes) >= LONG_VOLUME, "incomplete sender volume")

    def peak(n):
        return round(max(sum(sizes[i:i+n]) for i in range(len(sizes)-n+1))*80/n/1e6, 4)

    return dict(peak_100ms=peak(1), peak_1s=peak(10), peak_5s=peak(50),
                excess_bytes=maximum, boost_bins=sum(t>RATE for _,t in samples),
                bytes=sum(sizes))


def audit(rows, profile, digest):
    return compare_modes(rows, profile, digest, MODES, ORDER, ((0,2),(1,3),(0,1),(2,3)),
                         lambda mode: mode[4]=="1", lambda mode: mode[-2:])


def compare_modes(rows, profile, digest, modes, order, contrasts, capped, label, *, restore_ms=0):
    check(profile in ("step", "weak", "steady"), "wrong profile")
    check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "bad digest")
    check(tuple(r["control"] for r in rows) == order, "wrong counterbalanced order")
    check(len({tuple(map(tuple,r["fresh"])) for r in rows}) == len(rows), "duplicate series")
    results = []
    for row in rows:
        mode = row["control"]
        check(row["digest"] == digest and row.get("core_build") is True
              and row.get("compensation") is True and "window" not in row, "wrong trial")
        r = trial(row, "0.25%" if profile=="weak" else "0%", "cap", 1, 60)
        r.update(control=mode, **opens(row,profile=="steady",restore_ms=restore_ms),
                 sender=sender(row["meter"], capped(mode)),
                 recovery=recovery(row["events"][0]["streams"], row["changes"]))
        results.append(r)
    arms = {}
    for mode in modes:
        group = [r for r in results if r["control"]==mode]
        a = summarize(group)
        times = [t for r in group for w in r["windows"].values() for t in w["first"]]
        a.update(first_ms=latency(times), above_500=sum(t>500 for t in times),
                 phases={k:latency([t for r in group for t in r["windows"][k]["first"]])
                         for k in group[0]["windows"]},
                 sender={k: median(r["sender"][k] for r in group) for k in group[0]["sender"]},
                 max_excess_bytes=max(r["sender"]["excess_bytes"] for r in group),
                 chunks_1s=[median(r["recovery"][i]["one_second"] for r in group)
                            for i in range(len(group[0]["recovery"]))])
        arms[mode] = a
    pairs = {}
    for x,y in contrasts:
        diffs = []
        for start in range(0,len(order),len(modes)):
            block = {r["control"]:r for r in results[start:start+len(modes)]}
            a,b = block[modes[x]],block[modes[y]]
            diffs.append(dict(p95_ms=round(b["first_ms"]["p95"]-a["first_ms"]["p95"],3),
                              down_pct=round(100*(b["d"]["mbps"]/a["d"]["mbps"]-1),2),
                              up_pct=round(100*(b["u"]["mbps"]/a["u"]["mbps"]-1),2)))
        pairs[label(modes[x])+" to "+label(modes[y])] = diffs
    return dict(profile=profile,digest=digest,arms=arms,pairs=pairs,results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile")
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(line) for line in args.path.read_text().splitlines()],
                           args.profile, args.digest), indent=2))
