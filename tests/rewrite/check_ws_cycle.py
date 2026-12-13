"""Validate continuous, independently scheduled TFO failure and recovery series."""
import argparse
import json
from pathlib import Path

from bench_ws_direction import sequence
from check_ws_direction import rate
from check_ws_duplex import links
from check_ws_phases import verify_cc
from check_ws_soak import SERVICES, durations, number, percentiles, require
from check_ws_trace import split


MODES = ("plain", "off", "on", "adaptive")
PERIODS = (("warm", 0, 4), ("fault1", 4, 12), ("restored", 12, 42),
           ("before2", 42, 44), ("fault2", 44, 48), ("all", 0, 48))


def edge_deltas(edges, rep, mode):
    require(len(edges) == 48, "missing snapshot")
    prev = {"accepted": 1, "syn": 0, "drops": 0}
    deltas = []
    for i, (row, traffic) in enumerate(zip(edges, sequence(rep) * 3, strict=True)):
        require(row["edge"] == i + 1 and 0 <= row["time"] - (8*i + 7) < .5,
                "late or misplaced snapshot")
        require(all(type(row[k]) is int for k in (*prev, "auth")), "invalid edge counts")
        delta = {k: row[k] - prev[k] for k in prev}
        require(row["auth"] == row["accepted"] and delta["accepted"] == 10 + len(traffic.replace("idle", "")),
                "incomplete window authentication")
        require(min(delta.values()) >= 0 and delta["syn"] + delta["drops"] <= delta["accepted"],
                "inconsistent SYN accounting")
        failed = 4 <= i < 12 or i >= 44
        require(delta["syn" if failed else "drops"] == 0, "misplaced fault")
        deltas.append(delta)
        prev = {k: row[k] for k in prev}
    if mode == "plain":
        require(not prev["syn"] and not prev["drops"], "plain path using TFO")
    else:
        for key, a, b in (("syn", 0, 4), ("drops", 4, 12)):
            require(any(d[key] for d in deltas[a:b]), "missing initial TFO use or fault")
    if mode == "off":
        require(all(d["accepted"] == d["syn"] + d["drops"] for d in deltas),
                "unprotected control bypassed TFO")
    return deltas


def queues(head, tail):
    for which in ("before", "after"):
        rows = head[which] if which == "before" else tail[which]
        links({k: q for k, q in rows.items() if k != "50:"}, "fifo")
        fault = rows["50:"]
        require(fault["kind"] == "netem" and fault["parent"] == "1:5" and
                fault["options"]["loss-random"] == dict(loss=1, correlation=0)
                and fault["packets"] == fault["bytes"] == 0, "wrong fault lane")
    require(head["before"]["50:"]["drops"] == 0, "stale fault queue")
    for q in (head["exit_start"], tail["exit_end"]):
        require(q["handle"] == "40:" and q["parent"] == "1:4" and q["kind"] == "netem"
                and q["drops"] == 0 and q["options"]["limit"] == 4096 and
                q["options"]["delay"] == dict(delay=.02, jitter=0, correlation=0), "exit path")
    require(tail["exit_end"]["bytes"] - head["exit_start"]["bytes"] >= 192 * 2**20,
            "incomplete exit traffic")
    for k in ("2", "3"):
        for suffix, counter, minimum in (("2:", "bytes", 96 * 2**20), ("1:", "overlimits", 1),
                                         ("0:", "drops", 1)):
            key = k + suffix
            require(tail["after"][key][counter] - head["before"][key][counter] >= minimum, "access path")


def check(text, rep, mode):
    lines = text.splitlines()
    require(lines.count("mtu 1500") == lines.count("FINISHED") == 1 and
            "Traceback" not in text and "exception was never retrieved" not in text, "guest failure")
    rows = [json.loads(s) for s in lines[:lines.index("FINISHED")] if s.startswith("{")]
    require(len(rows) == 3 + 384 + 48 + 48 + 2 + 480, "record count")
    head, first, cc = rows[:3]
    last, tail = rows[-482:-480]
    body, trace = rows[3:-482], rows[-480:]
    require(head["rep"] == rep and head["guard"] == mode and mode in MODES, "wrong guest")
    verify_cc(cc, "bbr")
    require(384 <= last["elapsed"] < 424 and first["cold_ms"] > 0, "duration")
    require(tail["verified"] == tail["auth"] == tail["accepted"] == 529, "incomplete trial")
    queues(head, tail)
    edges = [r for r in body if "edge" in r]
    deltas = edge_deltas(edges, rep, mode)
    drops = tail["after"]["50:"]["drops"]
    require(edges[-1]["drops"] == drops <= tail["recovery"]["TCPSynRetrans"] and
            edges[-1]["syn"] == tail["syn"], "inconsistent final counters")
    beats = [r for r in body if "beat" in r]
    require([r["beat"] for r in beats] == list(range(384)) and
            all(number(b["ms"]) and b["ms"] > 0 for b in beats), "heartbeat loss")
    windows = sorted((r for r in body if "n" in r), key=lambda r: r["n"])
    require(len(windows) == 48 and [r["seq"] for r in trace] == list(range(480)), "sequence")
    for i, name in enumerate(sequence(rep) * 3):
        w = windows[i]
        require(w["n"] == i and w["mode"] == name, "schedule")
        durations(w["short"], 10)
        durations(w["bulk"], len(name.replace("idle", "")))
        w.update(deltas[i])
        q = w["queue"]
        require(449 <= q["start"] <= q["end"] < 500 and set(q["backlog"]) == set(head["before"])
                and min(q["backlog"].values()) >= 0, "queue sample")
        for j, (lag, total) in enumerate(w["short"]):
            r = trace[10*i+j]
            split(r["trace"], lag, r["phase"], total)
    samples = [first["usage"], *(b["sample"] for b in beats), last["usage"]]
    cpu = sum(samples[-1][k][0]-samples[0][k][0] for k in SERVICES)/first["hz"]
    rss = max(sum(s[k][1] for k in SERVICES) for s in samples)*first["page"]/2**20
    require(cpu > 0 and rss > 0, "invalid process samples")
    return dict(windows=windows, beats=[b["ms"] for b in beats], cpu=cpu, rss=rss,
                cold=first["cold_ms"], retrans=tail["recovery"]["TCPSynRetrans"])


def report(mode, runs):
    require(len(runs) == 4, "four guests required")
    ws = [w for run in runs for w in run["windows"]]
    print(mode, "cold", [r["cold"] for r in runs], "cpu", round(sum(r["cpu"] for r in runs), 2),
          "peakMiB", max(r["rss"] for r in runs), "heart", percentiles([b for r in runs for b in r["beats"]]),
          "synRetries", sum(r["retrans"] for r in runs),
          "maxLag", max(l for w in ws for l, _ in w["short"]+w["bulk"]),
          "crossed", sum(d >= 8000 for w in ws for _, d in w["bulk"]))
    for run in runs:
        windows = run["windows"]
        print("loss by window", [(w["n"], w["drops"]) for w in windows if w["drops"]],
              "resumed window", next((w["n"] for w in windows[12:] if w["syn"]), None))
    for name, a, b in (*PERIODS, ("healthy", 0, 48), ("fault", 0, 48)):
        def selected(w):
            failed = 4 <= w["n"] < 12 or w["n"] >= 44
            if name in ("healthy", "fault"):
                return failed == (name == "fault")
            return a <= w["n"] < b

        windows = [w for w in ws if selected(w)]
        values = [t for w in windows for _, t in w["short"]]
        print(name, "n", len(values), "p50/95/99/max", *percentiles(values),
              "above1s", sum(t > 1000 for t in values), "down/up", rate(windows, "D"), rate(windows, "U"),
              "syn/drops", sum(w["syn"] for w in windows), sum(w["drops"] for w in windows),
              "P95 by guest", [percentiles([t for w in r["windows"] if selected(w) for _, t in w["short"]])[1] for r in runs])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("logs", type=Path, nargs=4)
    args = parser.parse_args()
    report(args.mode, [check(p.read_text(), i, args.mode) for i, p in enumerate(args.logs)])
