"""Validate authenticated WS × SOCKS handshake trials without mixing fallback and success."""
import argparse
import json
from pathlib import Path

from check_ws_duplex import arm
from check_ws_phases import order, report, timings, verify_cc
from check_ws_soak import number, percentiles, require

POLICIES = ("base-off", "base-on", "fast-off", "fast-on")


def verify_exit(row, policy, support, *, unused=0, blocked=False):
    fast = policy.startswith("fast-")
    require(row["support"] is support and row["tfo"] is fast, "wrong Fast Open profile")
    require(row["accepted"] == 177 + unused and row["auth"] == 177, "authentication count")
    require(type(row["first"]) is bool and type(row["syn"]) is int, "invalid SYN evidence")
    if support and fast and not blocked:
        if policy == "fast-guard-on":
            require(0 < row["syn"] <= 176 + row["first"], "invalid guarded SYN count")
        else:
            require(row["syn"] == 176 + row["first"], "missing warm SYN data")
    else:
        require(not row["first"] and row["syn"] == 0, "unexpected SYN data")
    start, end = row["start"], row["end"]
    for link in (start, end):
        opts = link["options"]
        require(link["kind"] == "netem" and link["handle"] == "40:" and link["parent"] == "1:4"
                and opts["limit"] == 4096 and opts["delay"] == dict(delay=.02, jitter=0, correlation=0)
                and set(opts) <= {"delay", "limit", "ecn", "gap"} and link["drops"] == 0,
                "invalid exit queue")
    require(end["bytes"] - start["bytes"] >= 64 * 2**20, "insufficient exit traffic")


def read(text, rep, support, trace_check=None, *, policies=POLICIES, verify=verify_exit, client="cubic", queues=None, fault=None):
    lines = text.splitlines()
    require(lines.count("mtu 1500") == lines.count("FINISHED") == 1
            and "Traceback" not in text and "exception was never retrieved" not in text, "guest failure")
    rows = [json.loads(s) for s in lines[:lines.index("FINISHED")] if s.startswith("{")]
    require(len(rows) == len(policies) * 152, "incomplete run")
    sequence = order(rep, policies) if len(policies) == 4 else policies[::(-1 if rep % 2 else 1)]
    result = {}
    for index, policy in enumerate(sequence):
        group = rows[152*index:152*(index+1)]
        exit_row = group.pop()
        evidence = verify(exit_row, policy, support)
        verify_cc(group.pop(2), "bbr", client)
        ext = group.pop(-2)["recovery"]
        require(len(ext) == 16 and ext["TCPDelivered"] > 0 and
                all(type(n) is int and n >= 0 for n in ext.values()), "invalid TCP counters")
        stamps = group.pop(-2)
        require(stamps["early"] is policy.endswith("-on"), "profile mismatch")
        cold = group[1]["cold_ms"]
        require(number(cold) and cold > 0, "initial request")
        queue = queues[policy] if queues else "fifo"
        if fault:
            evidence = {**(evidence or {}), **fault(group, policy, ext)}
        r = arm(group, rep, policy, queue_policy=queue, loss=.0025)
        require(r["parentdrops"] > 0 and (queue != "fifo" or not r["leafdrops"]), "unexpected drops")
        if queues:
            r["leaves"] = [(group[0]["before"][k], group[-1]["after"][k]) for k in ("22:", "32:")]
        timings(r["windows"], stamps["phases"])
        if trace_check:
            trace_check(r["windows"], stamps["phases"], exit_row["trace"])
        r.update(ext=ext, syn=exit_row["syn"], initial_syn=exit_row["first"], cold=cold)
        if evidence:
            r.update(evidence)
        result[policy] = r
    return result


def samples(run, policy):
    return [p[3] for w in run[policy]["windows"] for p in w["parts"]]


def paired(run, control, candidate):
    a, b = (percentiles(samples(run, key)) for key in (control, candidate))
    return [round(100 * (x - y) / x, 2) for x, y in zip(a[:3], b[:3])]


def summarize(runs):
    for policy in POLICIES:
        print(policy, "syn", sum(r[policy]["syn"] for r in runs),
              "initial (ms, SYN data)", [(r[policy]["cold"], r[policy]["initial_syn"]) for r in runs])
        print(policy, "over 1s by guest", [sum(t > 1000 for t in samples(r, policy)) for r in runs])
        for guest, run in enumerate(runs):
            for w in run[policy]["windows"]:
                for part in w["parts"]:
                    if part[3] > 1000:
                        print(policy, "slow", guest, w["n"], w["mode"], part)
    for control, candidate in (("base-off", "fast-on"), ("base-off", "base-on"),
                               ("base-on", "fast-on"), ("fast-off", "fast-on")):
        print(control, "to", candidate, "P50/95/99 reduction % by guest",
              [paired(r, control, candidate) for r in runs])
    report(runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs=4, type=Path)
    parser.add_argument("--fallback", action="store_true")
    args = parser.parse_args()
    summarize([read(log.read_text(), i, not args.fallback) for i, log in enumerate(args.logs)])
