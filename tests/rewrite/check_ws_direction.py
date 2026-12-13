"""Compare repeated direction trials, keeping launch offsets aligned."""
import argparse
import json
from pathlib import Path
from statistics import median

from bench_ws_direction import sequence
from check_ws_soak import durations, number, percentiles, require, SERVICES


def read_pair(text, rep, wide=False, split=False):
    lines = text.splitlines()
    require(lines.count("FINISHED") == 1 and "Traceback" not in text, "guest exit")
    require("qdisc netem 20: parent 1:2 limit 1000 delay 20ms loss 0.25% rate 100Mbit" in lines, "shape")
    rows = [json.loads(line) for line in lines if line.startswith("{")]
    if split:
        wide = True
        order = (False, "send", "receive")
        order = order[rep:] + order[:rep]
    else:
        order = (rep == 1, rep != 1)
    require(len(rows) == 100 * len(order), "incomplete comparison")
    pair = {}
    for i, bounded in enumerate(order):
        meta, start, *records, end, final = rows[i * 100:(i + 1) * 100]
        require(meta["rep"] == rep and type(meta["bounded"]) is type(bounded) and meta["bounded"] == bounded, "order")
        require(meta.get("wide", False) is wide, "wrong scenario")
        if wide:
            require(meta["limits"] == [2097152, 2097152], "socket ceilings")
            require(meta["calibration"] == [1310720, 1572864], "socket calibration")
        else:
            require(meta["limits"] == [212992, 212992], "original socket ceilings")
        require(80 <= end["elapsed"] < 120 and final["verified"] == 177, "completion")
        windows = sorted((w for w in records if "n" in w), key=lambda w: w["n"])
        beats = [r for r in records if "beat" in r]
        require([r["beat"] for r in beats] == list(range(80)), "heartbeat gaps")
        require(all(number(r["ms"]) and r["ms"] > 0 for r in beats), "heartbeat timing")
        for n, (w, mode) in enumerate(zip(windows, sequence(rep), strict=True)):
            require(w["n"] == n and w["mode"] == mode, "schedule")
            durations(w["short"], 10)
            durations(w["bulk"], len(mode.replace("idle", "")))
            a, b, backlog, drops = w["queue"]
            require(449 <= a <= b < 500 and backlog >= 0 and drops >= 0, "queue sample")
            require(all(x[1] < 5000 for x in w["bulk"]), "overlapping transfers")
        samples = [start["usage"], *(b["sample"] for b in beats), end["usage"]]
        rss = max(sum(s[k][1] for k in SERVICES) for s in samples) * start["page"] / 2**20
        cpu = sum(samples[-1][k][0] - samples[0][k][0] for k in SERVICES) / start["hz"]
        require(cpu > 0 and rss > 0 and final["counters"]["drops"] > 0, "accounting")
        pair[bounded] = dict(windows=windows, cpu=cpu, rss=rss, counters=final["counters"],
                             limits=meta["limits"], hearts=[r["ms"] for r in beats])
    return pair


def rate(windows, direction):
    active = [w["bulk"][w["mode"].index(direction)] for w in windows if direction in w["mode"]]
    return round(4 * 2**20 * 8 * len(active) / (1000 * sum(t - lag for lag, t in active)), 3) if active else None


def report(pairs):
    require(len(pairs) == 3, "three pairs required")
    for bounded in ((False, "send", "receive") if "send" in pairs[0] else (False, True)):
        arms = [pair[bounded] for pair in pairs]
        all_windows = [w for a in arms for w in a["windows"]]
        print("bounded", bounded, "limits", [a["limits"] for a in arms])
        print("cpu", round(sum(a["cpu"] for a in arms), 3), "peakMiB", round(max(a["rss"] for a in arms), 3),
              "heart", percentiles([t for a in arms for t in a["hearts"]]),
              "retrans", sum(a["counters"]["retrans"] for a in arms))
        print("mode queueMedianBytes slot500Median shortP50/95/99/max down up maxLag")
        for mode in ("idle", "D", "U", "DU", "all"):
            windows = [w for w in all_windows if mode == "all" or w["mode"] == mode]
            print(mode, median(w["queue"][2] for w in windows), median(w["short"][1][1] for w in windows),
                  *percentiles([t for w in windows for _, t in w["short"]]),
                  rate(windows, "D"), rate(windows, "U"),
                  max(lag for w in windows for lag, _ in w["short"] + w["bulk"]))
        for mode in ("D", "U", "DU"):
            for i, arm in enumerate(arms):
                ws = [w for w in arm["windows"] if w["mode"] == mode]
                print(mode, i, *percentiles([v for w in ws for _, v in w["short"]]),
                      rate(ws, "D"), rate(ws, "U"), max(t for w in ws for _, t in w["bulk"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs=3, type=Path)
    parser.add_argument("--wide", action="store_true")
    parser.add_argument("--split", action="store_true")
    args = parser.parse_args()
    report([read_pair(p.read_text(), i, args.wide, args.split) for i, p in enumerate(args.logs)])
