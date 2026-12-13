"""Read the complete serial log of the isolated WebSocket netem test."""
import argparse
import json
import math
from pathlib import Path
import re


def check(text, count=600):
    lines = text.splitlines()
    if count < 4 or lines.count("FINISHED") != 1:
        raise ValueError("incomplete guest run")
    end = lines.index("FINISHED")
    settings = "qdisc netem 20: parent 1:2 limit 1000 delay 20ms loss 0.25%"
    if lines.count(settings) != 1 or lines.index(settings) >= end:
        raise ValueError("unexpected netem configuration")
    stop = lines.index(settings)
    rows = [json.loads(line) for line in lines[:stop] if line.startswith("{")]
    if len(rows) != 6:
        raise ValueError("incomplete pairs")
    for i, row in enumerate(rows):
        if row["rep"] != i // 2 or row["enabled"] is not (i % 4 in (1, 2)):
            raise ValueError("incorrect order")
        samples = row["samples_ms"]
        if len(samples) != count or any(type(v) not in (float, int) or not 0 < v < 1e6 for v in samples):
            raise ValueError("invalid timing sample")
        if any(type(row[k]) is not int or row[k] < 0 for k in ("packets", "drops", "retrans")):
            raise ValueError("invalid counter")
        if row["packets"] < count * 4 or not 0 < row["cpu_s"] < 1e6:
            raise ValueError("missing traffic or CPU accounting")
    total = re.search(r"(\d+) pkt \(dropped (\d+),", lines[stop + 1])
    if not total or any(sum(r[key] for r in rows) > int(total[i])
                        for i, key in enumerate(("packets", "drops"), 1)):
        raise ValueError("inconsistent queue totals")
    if count >= 600 and any(not r["drops"] or not r["retrans"] for r in rows):
        raise ValueError("missing weak-link evidence")
    return rows


def summarize(label, rows):
    samples = sorted(x for row in rows for x in row["samples_ms"])
    quantiles = [samples[math.ceil(len(samples) * p / 100) - 1] for p in (50, 95, 99)]
    return [label, len(samples), *quantiles, max(samples), sum(x > 500 for x in samples),
            *[round(sum(r[key] for r in rows), 4) for key in ("packets", "drops", "retrans", "cpu_s")]]


def windows(rows):
    for i in range(0, len(rows), 2):
        off, on = sorted(rows[i:i+2], key=lambda row: row["enabled"])
        for start in range(0, len(off["samples_ms"]) - 99, 100):
            yield (off["rep"], start, *(sorted(row["samples_ms"][start:start+100])[98]
                                        for row in (off, on)))


def report(rows):
    print("arm count p50 p95 p99 max over500 packets drops retrans childCPU")
    for row in rows:
        print(*summarize(str(row["rep"]) + ("-on" if row["enabled"] else "-off"), [row]))
    for enabled in (False, True):
        print(*summarize("on" if enabled else "off", [r for r in rows if r["enabled"] is enabled]))


    batches = list(windows(rows))
    if batches:
        print("rep start offP99 onP99")
        for batch in batches:
            print(*batch)
        print("onP99 higher", sum(b[3] > b[2] for b in batches), "of", len(batches))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--count", type=int, default=600)
    args = parser.parse_args()
    report(check(args.log.read_text(), args.count))
