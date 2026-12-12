"""Validate cold and repeated Hysteria2 bursts in a four-profile RTT sweep."""
import argparse
import json
from pathlib import Path

from check_native import latency, resources
from check_rto import check

PROFILES = {"wave": (40, 40), "access": (20, 40), "exit": (40, 20), "both": (20, 20)}
ORDER = ("socks", "http", "http", "socks", "socks", "http")
STEPS = ("dispatch", "local", "to_handler", "negotiation", "to_payload", "return")


def trial(row, profile, protocol):
    check((row["access_rtt_ms"], row["exit_rtt_ms"]) == PROFILES[profile]
          and row["exit"] == protocol and row["layer"] == "hysteria"
          and row["rate"] == 60 and row["throttles"] == 0 and row["loss"] == "0%",
          "wrong first-wave profile")
    check(len(row["samples"]) == 20, "missing burst")
    usage = resources(row["resources"], 20, interval=4, names=("client", "core"))
    values = []
    for i, sample in enumerate(row["samples"]):
        times = sample["offsets_ns"]
        due = i//4 * 1_000_000_000
        check(sample["seq"] == i+1 and len(times) == 7
              and all(type(x) is int for x in times) and times[0] == due
              and times[1]-due <= 100_000_000 and times[-1] < due+1_000_000_000
              and times[1] >= due and all(b > a for a, b in zip(times[1:], times[2:])),
              "bad schedule or phase sequence")
        phases = {name: round((b-a)/1e6, 6) for name, a, b in zip(STEPS, times[:-1], times[1:])}
        values.append(dict(phases, ttfb=round((times[-1]-times[1])/1e6, 6),
                           scheduled=round((times[-1]-due)/1e6, 6)))
    return dict(exit=protocol, usage=usage, values=values)


def summarize(values):
    return {key: latency([s[key] for s in values]) for key in values[0]}


def compare(rows, profile):
    check(len(rows) == len(ORDER), "expected three pairs")
    check(all("lead" not in r for r in rows), "unexpected ingress preparation")
    runs = [trial(r, profile, p) for r, p in zip(rows, ORDER)]
    result = {}
    for phase, span in (("cold", slice(4)), ("repeat", slice(4, None))):
        result[phase] = {p: summarize([s for r in runs if r["exit"] == p for s in r["values"][span]])
                         for p in ("socks", "http")}
        paired = []
        for i in range(0, 6, 2):
            pair = {r["exit"]: summarize(r["values"][span])["ttfb"]["p95"] for r in runs[i:i+2]}
            paired.append(dict(pair, reduction_pct=round(100*(1-pair["http"]/pair["socks"]), 2)))
        result[phase]["pairs"] = paired
    result["usage"] = [r["usage"] for r in runs]
    return result


def sweep(directory):
    reports = {}
    for profile in PROFILES:
        lines = (directory/f"{profile}.jsonl").read_text().splitlines()
        reports[profile] = compare([json.loads(line) for line in lines], profile)
    estimates = []
    for protocol in ("socks", "http"):
        for phase in ("cold", "repeat"):
            med = {key: report[phase][protocol]["ttfb"]["p50"] for key, report in reports.items()}
            predicted = med["access"] + med["exit"] - med["wave"]
            estimates.append(dict(protocol=protocol, phase=phase,
                                  access_rtts=round((med["wave"]-med["access"])/20, 3),
                                  exit_rtts=round((med["wave"]-med["exit"])/20, 3),
                                  predicted_ms=round(predicted, 3), actual_ms=med["both"],
                                  residual_ms=round(med["both"]-predicted, 3)))
    return dict(reports=reports, estimates=estimates)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(sweep(args.directory), indent=2))
