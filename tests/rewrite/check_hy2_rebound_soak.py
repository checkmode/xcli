"""Verify the continuous session and three independent short HY2 pairs."""
import argparse
import json
from pathlib import Path

from check_hy2_scoped_soak import check, latency, require, stats, timing_ok
from check_hy2_soak_gaps import summary

MODES = ("stock", "bounded")


def serial(path):
    text = path.read_text()
    lines = text.splitlines()
    require(lines.count("FINISHED") == 1 and "Traceback" not in text and "Exception" not in text)
    end = lines.index("FINISHED")
    require(not any(line.startswith("{") for line in lines[end:]))
    return [json.loads(line) for line in lines[:end] if line.startswith("{")]


def matched(pair, direction):
    # Compare only dispatches while both downloads (or both uploads) are active.
    start, step, count = (0, .125, 40) if direction == "down" else (40, .25, 20)
    samples = [[], []]
    failures = [0, 0]
    for windows in zip(*pair, strict=True):
        stop = min(w["marks"][-1] if direction == "down" else w["up"] for w in windows)
        for i in range(count):
            probes = [w["probes"][start+i] for w in windows]
            if any(i*step + p[0]/1000 >= stop for p in probes):
                break
            for j, (delay, t, size) in enumerate(probes):
                if size:
                    samples[j].append(delay+t)
                else:
                    failures[j] += 1
    return [dict(**latency(s), failures=n) for s,n in zip(samples, failures)]


def analyze(groups):
    require(len(groups) == 4)
    hashes = groups[0][0][0]["hashes"]
    seen = {k:set() for k in ("marks", "received", "sent")}
    results = []
    for i, batch in enumerate(groups):
        modes = MODES[::-1] if i == 2 else MODES
        require(len(batch) == 2)
        pair = {}
        for mode, data in zip(modes, batch):
            head = data[0]
            require(head["hashes"] == hashes and head.get("rtt_ms") == 100)
            require(head["upload_offset"] == 10)
            ws = check(data, mode, 60 if i == 0 else 2)
            for w in ws:
                for key, keys in seen.items():
                    sample = tuple(w[key])
                    require(sample not in keys)
                    keys.add(sample)
            pair[mode] = ws
        ordered = [pair[m] for m in MODES]
        good = [k for k, windows in enumerate(zip(*ordered)) if all(map(timing_ok, windows))]
        result = dict(timing_pass=good, down=matched(ordered, "down"), up=matched(ordered, "up"))
        if good:
            subset = [[ws[k] for k in good] for ws in ordered]
            result["matched_timing"] = {d: matched(subset, d) for d in ("down", "up")}
        for mode, data in zip(modes, batch):
            ws = pair[mode]
            result[mode] = dict(all=stats(ws), gaps=summary(ws), cold=data[0]["cold"],
                                elapsed=data[-1]["elapsed"], final=data[-1]["final"],
                                timing=stats([ws[k] for k in good]) if good else None)
        results.append(result)
    return dict(hashes=hashes, continuous=results[0], pairs=results[1:])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs=8, type=Path)
    rows = [serial(p) for p in parser.parse_args().logs]
    print(json.dumps(analyze([rows[i:i+2] for i in range(0,8,2)]), indent=2))
