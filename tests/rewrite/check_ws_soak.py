"""Verify a complete guest log and separate planned overlap from quiet slots."""
import argparse
import json
import math
from pathlib import Path
import re

SERVICES = ("nginx", "mihomo", "xray")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def durations(records, count):
    require(len(records) == count, "missing exchanges")
    for lag, elapsed in records:
        require(number(lag) and number(elapsed) and 0 <= lag < elapsed, "invalid exchange")


def check(text, seconds, enabled, legacy=False):
    require(seconds >= 10 and seconds % 10 == 0, "invalid duration")
    lines = text.splitlines()
    require(lines.count("FINISHED") == 1, "incomplete guest")
    require(not any("Traceback" in line or "exception was never retrieved" in line for line in lines),
            "guest error")
    shape = "qdisc netem 20: parent 1:2 limit 1000 delay 20ms loss 0.25% rate 100Mbit"
    require(lines.count(shape) == 1 and lines.index(shape) < lines.index("FINISHED"), "unexpected shape")
    rows = [json.loads(line) for line in lines[:lines.index(shape)] if line.startswith("{")]
    require(len(rows) == seconds // 10 + 3, "missing windows")
    begin, *windows, end, final = rows
    require(final["enabled"] is enabled and final["verified"] == 1 + 2 * seconds + seconds // 5,
            "incorrect profile or upgrade total")
    require(number(end["elapsed"]) and seconds <= end["elapsed"] < seconds + 60, "continuous time")
    require(number(begin["cold_ms"]) and begin["cold_ms"] > 0, "initial exchange")
    require(begin["hz"] > 0 and begin["page"] > 0, "invalid accounting units")
    samples = [begin["usage"]]
    for i, window in enumerate(windows):
        require(window["tick"] == i * 10, "window order")
        durations(window["bulk"], 2)
        durations(window["short"], 20)
        require(len(window["heart"]) == len(window["usage"]) == 10, "missing heartbeat or resource sample")
        require(all(number(ms) and ms > 0 for ms in window["heart"]), "heartbeat")
        require(("heart_lag" in window) != legacy, "wrong scheduler")
        if not legacy:
            durations(list(zip(window["heart_lag"], window["heart"], strict=True)), 10)
        samples.extend(window["usage"])
    samples.append(end["usage"])
    for name in SERVICES:
        previous = 0
        for sample in samples:
            cpu, pages = sample[name]
            require(type(cpu) is int and cpu >= previous and type(pages) is int and pages > 0, "invalid usage")
            previous = cpu
    totals = re.search(r"(\d+) pkt \(dropped (\d+),", lines[lines.index(shape)+1])
    c = final["counters"]
    require(totals and 0 < c["packets"] <= int(totals[1]) and 0 <= c["drops"] <= int(totals[2])
            and c["retrans"] >= 0, "queue totals")
    if seconds >= 1800:
        require(c["drops"] and c["retrans"], "no observed losses")
    return begin, windows, end, final


def percentiles(values):
    ordered = sorted(values)
    return [ordered[math.ceil(len(values) * q / 100) - 1] for q in (50, 95, 99, 100)]


def summary(checked):
    begin, windows, end, final = checked
    samples = [begin["usage"]] + [s for w in windows for s in w["usage"]] + [end["usage"]]
    short = [t for w in windows for _, t in w["short"]]
    # Fixed launch slots avoid reclassifying requests based on transfer performance.
    times = dict(short=short, launch=[w["short"][0][1] for w in windows],
                 second=[w["short"][1][1] for w in windows],
                 heart=[t for w in windows for t in w["heart"]],
                 lag=[t for w in windows for t, _ in w["short"]])
    if "heart_lag" in windows[0]:
        times["heart_lag"] = [t for w in windows for t in w["heart_lag"]]
    result = dict(enabled=final["enabled"], elapsed=end["elapsed"], verified=final["verified"],
                  cold=begin["cold_ms"], over500=sum(t > 500 for t in short),
                  second_over500=sum(t > 500 for t in times["second"]),
                  lag50=sum(t > 50 for w in windows for t, _ in w["short"]),
                  **{k: percentiles(v) for k, v in times.items()})
    for i, key in enumerate(("down", "up")):
        elapsed = [w["bulk"][i][1] - w["bulk"][i][0] for w in windows]
        result[key] = round(len(elapsed) * 4 * 2**20 * 8 / (1000 * sum(elapsed)), 3)
    result["cpu"] = {k: round((samples[-1][k][0] - samples[0][k][0]) / begin["hz"], 3)
                     for k in SERVICES}
    result["rss"] = round(max(sum(s[k][1] for k in SERVICES) for s in samples)
                          * begin["page"] / 2**20, 3)
    result["tcp"] = {k: final["counters"][k] for k in ("packets", "drops", "retrans")}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--seconds", type=int, default=1800)
    parser.add_argument("--early", action="store_true")
    parser.add_argument("--legacy", action="store_true", help="only for the original window-barrier run")
    args = parser.parse_args()
    print(json.dumps(summary(check(args.log.read_text(), args.seconds, args.early, args.legacy)), sort_keys=True))
