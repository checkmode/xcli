"""Split request delays at the authenticated synthetic exit and flag guest-wide SYN activity."""
import argparse
from pathlib import Path

from check_ws_fixed import POLICIES, read, summarize
from check_ws_soak import number, percentiles, require


def split(row, launch, stamps, total):
    accepted, hello, auth, connect, syn, poll = row
    sent, arrived = stamps
    times = [launch, sent, accepted, hello, auth, connect, arrived, total]
    require(all(number(t) for t in times) and times == sorted(times), "noncausal SOCKS trace")
    require(type(syn) is int and syn >= 0, "invalid SYN counter")
    if poll is not None:
        delay, access, exit_count = poll
        require(number(delay) and 749 <= delay <= arrived - launch + 1, "invalid poll timing")
        require(all(type(n) is int and n >= 0 for n in (access, exit_count)), "invalid pending counts")
    elif arrived - launch > 900:
        raise ValueError("missing slow poll")
    return [round(b - a, 3) for a, b in zip(times, times[1:])], syn, poll


def attach(windows, phases, trace):
    require(len(trace) == len(phases) == 160, "missing trace")
    for w in windows:
        w["trace"] = []
        for i, (launch, total) in enumerate(w["short"]):
            seq = 10 * w["n"] + i
            w["trace"].append(split(trace[seq], launch, phases[seq], total))


def overlap(runs):
    rows = [(total, t, syn, poll, w["mode"])
            for run in runs for arm in run.values() for w in arm["windows"]
            for (_, total), (t, syn, poll) in zip(w["short"], w["trace"], strict=True)]
    for label, data in (("above1s", [r for r in rows if r[0] > 1000]),
                        ("upTo1s", [r for r in rows if r[0] <= 1000])):
        if not data:
            continue
        print(label, "n", len(data), "SYN overlap", sum(r[2] > 0 for r in data),
              "polls", sum(r[3] is not None for r in data),
              "pending access/exit", *[sum(bool(r[3] and r[3][i]) for r in data) for i in (1, 2)],
              "modes", {m: sum(r[4] == m for r in data) for m in ("idle", "D", "U", "DU")})
        for k, column in enumerate(zip(*(r[1] for r in data))):
            print(label, k, "min/median/p95/p99/max", min(column), *percentiles(column))
        ratio = [round(100 * r[1][1] / r[0], 2) for r in data]
        print(label, "preAccept %", min(ratio), *percentiles(ratio))


def optimistic_bound(values):
    # Even instantaneous completion of all >1s samples cannot beat this P95.
    original = percentiles(values)[1]
    best = percentiles([0 if t > 1000 else t for t in values])[1]
    return original, best, round(100 * (original - best) / original, 2)


def breakdown(runs):
    for policy in POLICIES:
        rows = [(g, w["n"], w["mode"], i, total, *trace)
                for g, run in enumerate(runs) for w in run[policy]["windows"]
                for i, ((_, total), trace) in enumerate(zip(w["short"], w["trace"], strict=True))]
        require(len(rows) == 640, "wrong trace count")
        print(policy, "P95 current/best/reduction %", *optimistic_bound([r[4] for r in rows]))
        print(policy, "local/preAccept/greeting/auth/CONNECT/payload/return")
        for group, data in (("all", rows), ("slow", [r for r in rows if r[4] > 1000])):
            if not data:
                continue
            print(group, len(data), "SYN overlap", sum(r[6] > 0 for r in data),
                  "polls", sum(r[7] is not None for r in data),
                  "pending access/exit", *[sum(bool(r[7] and r[7][i]) for r in data) for i in (1, 2)])
            for label, rank in (("median", 0), ("p95", 1), ("max", 3)):
                print(group, label, *[percentiles(c)[rank] for c in zip(*(r[5] for r in data))])
        for r in rows:
            if r[4] > 1000:
                print(policy, "detail", *r)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs=4, type=Path)
    parser.add_argument("--fallback", action="store_true")
    args = parser.parse_args()
    runs = [read(log.read_text(), i, not args.fallback, attach) for i, log in enumerate(args.logs)]
    overlap(runs)
    breakdown(runs)
    summarize(runs)
