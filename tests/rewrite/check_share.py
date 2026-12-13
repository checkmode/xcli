"""Verify two independent Hysteria2 users under one bottleneck."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_flow import check, latency, trial, LONG_VOLUME
from check_wave import SECOND, opens, recovery

DUET = ("duet", "duet-step")
DUET_ORDER = ("rapid", "pulse", "pulse", "rapid", "rapid", "pulse")
PROFILES = ("share", "share-weak", "share-step", "share-fixed")
CATCHUP = ("catchup", "catchup-weak", "catchup-step", "catchup-late")
CATCHUP_ORDER = ("balance", "catchup", "catchup", "balance", "balance", "catchup")
BALANCE = ("balance", "balance-weak", "balance-step", "balance-fixed", "balance-late")
BALANCE_ORDER = ("rapid", "balance", "balance", "rapid", "rapid", "balance")
ORDER = ("stock", "rapid", "rapid", "stock", "stock", "rapid")


def distribution(streams, offset=0):
    # Use only complete seconds while both transfers are still active,
    # skipping setup. Count verified 256 KiB chunks by delivery time.
    end = min(s[-2] for s in streams)//SECOND
    start = 1+offset//SECOND
    check(end > start, "too little overlap")
    buckets = [[sum(i*SECOND <= t < (i+1)*SECOND for t in s[2:-1]) for s in streams]
               for i in range(start, end)]
    jain = [(x+y)**2/(2*(x*x+y*y)) if x+y else None for x, y in buckets]
    active = [j for j in jain if j is not None]
    check(active, "no shared delivery")
    gap = max(b-a for s in streams for a, b in zip(s[1:-2], s[2:-1]))
    split = min(s[-2] for s in streams)
    remaining = sum(t > split for s in streams for t in s[2:-1])
    return dict(sum_elapsed_ms=round(sum(s[-1]-s[0] for s in streams)/1e6, 3),
                peer_finish_ms=[round(s[-1]/1e6, 3) for s in streams],
                tail_chunks=remaining, first_finish_ms=round(split/1e6, 3),
                max_gap_ms=round(gap/1e6, 3), chunks=buckets, median_jain=round(median(active), 4),
                worst_jain=round(min(active), 4), idle_seconds=jain.count(None),
                stalled_seconds=sum(min(v) == 0 for v in buckets),
                total_mbps=round(2*LONG_VOLUME*8*1000/max(s[-1] for s in streams), 3),
                finish_gap_ms=round(abs(streams[0][-1]-streams[1][-1])/1e6, 3))


def pair(data, profile, digest, arm):
    offset = 2*SECOND if profile.endswith("-late") else 0
    peers = data["peers"]
    check(len(peers) == 2, "missing peer")
    first = []
    results = []
    for i, row in enumerate(peers):
        check(row["actor"] == i and row["control"] == arm and row["digest"] == digest
              and row.get("compensation", True) is (not profile.endswith("-fixed")), "wrong shared profile")
        loss = "0.25%" if profile.endswith("-weak") else "0%"
        result = trial(row, loss, "cap", 1, 60, shared=True, download_offset=i*offset)
        if i == 0:
            usage = result["usage"]
        opened = opens(dict(row, changes=data["changes"]), not profile.endswith("-step"))
        first.extend(round((b-a)/1e6, 3) for a, b in row["fresh"])
        results.append(dict(first_ms=opened["first_ms"], max_lag_ms=opened["max_lag_ms"],
                            **{op: result[op]["mbps"] for op in "du"}))
    # Both observers sample the same three processes and the same queues.
    # Take one observer only. Never add the two views together.
    queues = peers[0]["queues"]
    check(all(q["bytes"] >= 2*LONG_VOLUME for q in queues.values()), "incomplete shared queues")
    return dict(control=arm, peers=results, first=first,
                cpu=usage["total_cpu_s"], peak=usage["sampled_peak_mib"],
                first_ms=latency(first), slow=sum(t>500 for t in first),
                drops={k: v["drops"] for k, v in queues.items()},
                **{op: distribution([p["events"][i]["streams"][0] for p in peers], offset if op == "d" else 0)
                   for i, op in enumerate("du")})


def compare(rows, profile, digest):
    check(profile in PROFILES+BALANCE+CATCHUP+DUET and len(rows) == 6, "expected a complete series")
    check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "bad digest")
    order = BALANCE_ORDER if profile in BALANCE else ORDER
    if profile in CATCHUP:
        order = CATCHUP_ORDER
    if profile in DUET:
        order = DUET_ORDER
    runs = [pair(row, profile, digest, arm) for row, arm in zip(rows, order)]
    if profile in DUET:
        for run, row in zip(runs, rows):
            streams = [peer["events"][0]["streams"][0] for peer in row["peers"]]
            run["recovery"] = recovery(streams, row["changes"])
    arms, gains = [], []
    for name in order[:2]:
        group = [r for r in runs if r["control"] == name]
        arm = dict(control=name, first_ms=latency([v for r in group for v in r["first"]]),
                   peer_p95=[latency([v for r in group for v in r["first"][i:i+72]])["p95"]
                             for i in (0, 72)],
                   slow=sum(r["slow"] for r in group), drops=sum(r["drops"]["40:"] for r in group),
                   cpu=median(r["cpu"] for r in group), peak=max(r["peak"] for r in group))
        for op in "du":
            arm[op] = dict(total_mbps=median(r[op]["total_mbps"] for r in group),
                           sum_elapsed_ms=median(r[op]["sum_elapsed_ms"] for r in group),
                           peer_finish_ms=[median(r[op]["peer_finish_ms"][i] for r in group)
                                           for i in (0, 1)],
                           finish_gap_ms=median(r[op]["finish_gap_ms"] for r in group),
                           tail_chunks=median(r[op]["tail_chunks"] for r in group),
                           max_gap_ms=max(r[op]["max_gap_ms"] for r in group),
                           worst_jain=min(r[op]["worst_jain"] for r in group),
                           stalled_seconds=sum(r[op]["stalled_seconds"] for r in group),
                           seconds=sum(len(r[op]["chunks"]) for r in group))
        arms.append(arm)
    for i in range(0, 6, 2):
        a, b = sorted(runs[i:i+2], key=lambda r: r["control"] != order[0])
        gains.append(dict(p95_reduction=round(100*(1-b["first_ms"]["p95"]/a["first_ms"]["p95"]), 2),
                          sum_elapsed_change_ms=round(b["d"]["sum_elapsed_ms"]-a["d"]["sum_elapsed_ms"], 3),
                          peer_finish_change_ms=[round(y-x, 3) for x, y in zip(
                              a["d"]["peer_finish_ms"], b["d"]["peer_finish_ms"])],
                          **{op: round(100*(b[op]["total_mbps"]/a[op]["total_mbps"]-1), 2)
                             for op in "du"}))
    return dict(profile=profile, digest=digest, arms=arms, gain_pct=gains, runs=runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES+BALANCE+CATCHUP+DUET)
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    print(json.dumps(compare([json.loads(line) for line in args.path.read_text().splitlines()],
                             args.profile, args.digest), indent=2))
