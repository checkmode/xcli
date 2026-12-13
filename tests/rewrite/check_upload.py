"""Compare receive windows and align four synthetic upload progress series."""
import argparse
from bisect import bisect_right
import json
from pathlib import Path

from check_factor import difference, measure_arm
from check_flow import check, latency, summarize
from check_ledger import telemetry, verify_delay

PROFILES = tuple(f"{kind}-{case}" for kind in ("upload", "probes") for case in ("step", "weak", "steady"))
ORDER = (8, 2, 2, 8, 8, 2)
MS = 10**6


def probe_intervals(phases):
    check(phases and phases[0][0] == "ready" and type(phases[0][1]) is int and
          -30_000*MS < phases[0][1] < -20_000*MS, "missing client start")
    prev = phases[0][1]
    intervals = []
    for i, (label, stamp) in enumerate(phases[1:]):
        check(label == ("enter", "drained", "leave")[i%3] and
              type(stamp) is int and prev < stamp < 20_500*MS, "wrong probe timeline")
        if label == "enter":
            intervals.append([stamp])
        else:
            intervals[-1].append(stamp)
        if label == "leave":
            check(stamp-prev >= 195*MS, "short ProbeRTT")
        prev = stamp
    # A phase may still be in progress when the fixture ends. Never infer
    # an exit timestamp or credit that interval with a completed probe.
    return intervals


def progress(row, window, probes=False):
    stamps = row["upload"]
    check(("phases" in stamps) == probes, "wrong client")
    intervals = probe_intervals(stamps["phases"]) if probes else []
    check(stamps["window_mib"] == window and type(stamps["window_mib"]) is int, "wrong stream window")
    stream = row["events"][1]["streams"][0]
    paths = {k: stamps[k] for k in ("app", "ingress", "egress")}
    paths["exit"] = stream[2:-1]
    peaks = {}
    for name, series in paths.items():
        check(len(series) == 256 and all(type(t) is int for t in series)
              and stream[0] <= series[0] <= series[-1] <= stream[-1]
              and all(a <= b for a, b in zip(series, series[1:])), "invalid chunk times")
        gap, i = max((b-a, j) for j, (a, b) in enumerate(zip(series, series[1:]), 1))
        peaks[name] = dict(gap_ms=round(gap/MS, 3), after_chunk=i,
                           start_ms=round(series[i-1]/MS, 3), first_16_ms=round(series[63]/MS, 3))
    # Headers shift byte offsets slightly. Use a full chunk of tolerance for
    # the first two boundaries and allow for clock conversion at the exit.
    for source, dest in (("app", "ingress"), ("ingress", "egress"), ("egress", "exit")):
        check(all(a <= b+5*MS for a, b in zip(paths[source], paths[dest][1:])), "inverted upload")
    gaps = []
    for i, (a, b) in enumerate(zip(paths["exit"], paths["exit"][1:]), 1):
        if b-a <= 100*MS:
            continue
        mid = (a+b)//2
        # One common instant. Do not compare unrelated maxima.
        counts = {k: bisect_right(series, mid) for k, series in paths.items()}
        pauses = {}
        for k, series in paths.items():
            ix = counts[k]
            if 0 < ix < len(series):
                pauses[k] = round((series[ix]-series[ix-1])/MS, 3)
        gap = dict(after_chunk=i, midpoint_ms=round(mid/MS, 3), chunks=counts, gap_ms=pauses)
        if probes:
            gap["inside_probe"] = any(len(p) == 3 and p[0] <= mid < p[2] for p in intervals)
        gaps.append(gap)
    return dict(peaks=peaks, gaps=gaps, probe_ms=[[round(t/MS, 3) for t in p] for p in intervals])


def compare(rows, profile, digest):
    check(profile in PROFILES and len(rows) == len(ORDER), "incomplete upload comparison")
    check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "invalid digest")
    kind, case = profile.split("-")
    runs, pairs = [], []
    for row, window in zip(rows, ORDER):
        r = measure_arm(row, case, 6, "bounded-warm", digest)
        verify_delay(row, r, 40)
        r.update(window_mib=window, sender=telemetry(row, case), progress=progress(row, window, kind == "probes"))
        runs.append(r)
        if len(runs)%2 == 0:
            pair = {e["window_mib"]: e for e in runs[-2:]}
            pairs.append(difference(pair[8], pair[2]))
    arms = {}
    for window in (8, 2):
        group = [r for r in runs if r["window_mib"] == window]
        times = [t for r in group for w in r["windows"].values() for t in w["first"]]
        gaps = [g for r in group for g in r["progress"]["gaps"]]
        arms[str(window)] = dict(**summarize(group), first_ms=latency(times),
                                 transfers_with_gap=sum(bool(r["progress"]["gaps"]) for r in group),
                                 gaps=len(gaps), ingress_also_paused=sum(
                                     g["gap_ms"].get("ingress", 0) > 100 for g in gaps))
    return dict(profile=profile, digest=digest, arms=arms, pairs=pairs, runs=runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    parser.add_argument("data", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    print(json.dumps(compare([json.loads(line) for line in args.data.read_text().splitlines()],
                             args.profile, args.digest), indent=2))
