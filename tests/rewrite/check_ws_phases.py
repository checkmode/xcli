"""Validate the 2x2 loss and WebSocket early-data experiment."""
import argparse
import json
from pathlib import Path
from statistics import median

from bench_ws_duplex import ALGORITHMS, FACTORS
from check_ws_direction import rate
from check_ws_duplex import arm
from check_ws_soak import number, percentiles, require


def order(rep, policies=FACTORS):
    return [policies[(rep + j) % 4] for j in (0, 1, 3, 2)]


def timings(windows, records):
    require(len(records) == len(windows) * 10, "missing exit timestamps")
    for w in windows:
        w["parts"] = []
        for i, (lag, total) in enumerate(w["short"]):
            sent, arrived = records[10*w["n"] + i]
            require(number(sent) and number(arrived) and lag <= sent < arrived < total,
                    "noncausal timestamps")
            w["parts"].append(tuple(round(v, 3) for v in
                                    (sent - lag, arrived - sent, total - arrived, total)))


def diagnostic_order(rep):
    return ("clean-on", "loss-on") if rep % 2 == 0 else ("loss-on", "clean-on")


def verify_cc(record, name, client="cubic"):
    require(record == {"server_cc": name, "client_cc": client}, "connection algorithms")


def read(text, rep, diagnostic=False, listener=None):
    lines = text.splitlines()
    require(lines.count("mtu 1500") == lines.count("FINISHED") == 1 and "Traceback" not in text,
            "guest failure")
    rows = [json.loads(s) for s in lines[:lines.index("FINISHED")] if s.startswith("{")]
    size = 151 if listener else 150 if diagnostic else 149
    policies = diagnostic_order(rep) if diagnostic else order(rep)
    if listener:
        policies = order(rep, ALGORITHMS if listener == "cc" else FACTORS)
        diagnostic = True
    require(len(rows) == size * len(policies), "incomplete guest")
    out = {}
    for i, policy in enumerate(policies):
        group = rows[i*size:(i+1)*size]
        if listener:
            verify_cc(group.pop(2), policy.split("-")[1] if listener == "cc" else "bbr")
        if diagnostic:
            ext = group.pop(-2)["recovery"]
            require(len(ext) == 16 and ext["TCPDelivered"] > 0 and
                    all(type(n) is int and n >= 0 for n in ext.values()), "invalid TCP counters")
        stamps = group.pop(-2)
        require(stamps["early"] is (not policy.endswith("-off")), "profile mismatch")
        loss = .0025 if policy.startswith("loss") else 0
        r = arm(group, rep, policy, queue_policy="fifo", loss=loss)
        require(not r["leafdrops"], "unplanned FIFO drop")
        require((r["parentdrops"] > 0) if loss else r["parentdrops"] == 0, "loss mismatch")
        timings(r["windows"], stamps["phases"])
        if diagnostic:
            r["ext"] = ext
        out[policy] = r
    return out


def report(runs):
    require(len(runs) == 4, "need four guests")
    for policy in runs[0]:
        arms = [r[policy] for r in runs]
        windows = [w for a in arms for w in a["windows"]]
        if "ext" in arms[0]:
            print(policy, {k: sum(a["ext"][k] for a in arms) for k in arms[0]["ext"]})
        print(policy, "drops", sum(a["parentdrops"] for a in arms),
              "retrans", sum(a["retrans"] for a in arms),
              "cpu", round(sum(a["cpu"] for a in arms), 2),
              "peakMiB", round(max(a["rss"] for a in arms), 2),
              "heart", percentiles([t for a in arms for t in a["heart"]]),
              "crossed", sum(any(t >= 8000 for _, t in w["bulk"]) for w in windows),
              "maxLag", max(lag for w in windows for lag, _ in w["bulk"] + w["short"]))
        print("mode p50/95/99/max local50 outbound50 return50 outbound95 return95",
              "down up over500 slowOutboundDominant")
        for mode in ("idle", "D", "U", "DU", "all"):
            ws = [w for w in windows if mode == "all" or mode == w["mode"]]
            parts = [p for w in ws for p in w["parts"]]
            columns = [percentiles(v) for v in zip(*parts)]
            slow = [p for p in parts if p[3] > 500]
            print(mode, *columns[3], *(c[0] for c in columns[:3]), columns[1][1], columns[2][1],
                  rate(ws, "D"), rate(ws, "U"), len(slow), sum(p[1] > p[3] / 2 for p in slow))
        print("duplex median queue upstream/downstream bytes",
              *[median(w["queue"]["backlog"][k] for w in windows if w["mode"] == "DU")
                for k in ("22:", "32:")])
        for rep, a in enumerate(arms):
            ws = a["windows"]
            print(rep, "p95", percentiles([p[3] for w in ws for p in w["parts"]])[1],
                  "down/up", rate(ws, "D"), rate(ws, "U"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs=4, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--diagnostic", action="store_true")
    mode.add_argument("--listener", choices=("cc", "bbr"))
    args = parser.parse_args()
    report([read(log.read_text(), i, args.diagnostic, args.listener) for i, log in enumerate(args.logs)])
