"""Verify native Xray dialer trials against explicitly identified binaries."""
import argparse
import json
from pathlib import Path
from check_native import latency, resources, sample
from check_reserve import verify
from check_rto import check

ORDER = ("stock", "warm", "warm", "stock", "stock", "warm")


def burst(rows, digest, slots):
    check(len(rows) == 6 and slots in (1, 4), "invalid comparison")
    check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "bad digest")
    result = []
    for row, arm in zip(rows, ORDER):
        check(row["reserve"] == arm and row["digest"] == digest and row["soak"] == 0
              and row["edge_loss"] == "0%" and row["exit_rtt_ms"] == 40
              and row["throttles"] == 0 and row["burst_cycles"] == 10
              and 25 <= row["elapsed"] <= 26, "invalid burst workload")
        check(len(row["samples"]) == 60, "missing exchange")
        batches, followup = [], []
        for i, s in enumerate(row["samples"]):
            sample(s, i+1)
            check(s["op"] == "e" and 0 < s["ttfb_ms"] <= s["ms"], "bad first byte")
            (batches if i%6 < 4 else followup).append(s["ttfb_ms"])
        stats = row["stats"]
        if arm == "stock":
            check(stats == {}, "unexpected reserve activity")
        else:
            check(all(type(v) is int and v >= 0 for v in stats.values())
                  and stats["hit"] + stats["miss"] == 60
                  and 0 <= stats["prepared"]-stats["hit"]-stats["stale"] <= slots
                  and stats["cut"] == stats["failed"] == 0, "reserve accounting")
        usage = resources(row["resources"], 60, interval=6)
        result.append(dict(arm=arm, stats=stats, burst=latency(batches),
                           first_burst=latency(batches[:4]),
                           repeat_burst=latency(batches[4:]), followup=latency(followup),
                           overall=latency(batches+followup), cpu_s=usage["total_cpu_s"],
                           peak_mib=usage["sampled_peak_mib"]))
    return result


def compare(rows, mode, digest, slots=1):
    if mode == "burst":
        return burst(rows, digest, slots)
    if mode == "paths":
        check(len(rows) == 18, "missing path")
        return {layer: verify(rows[i*6:i*6+6], "long", digest=digest, layer=layer)
                for i, layer in enumerate(("hysteria", "reality", "websocket"))}
    if mode == "pairs":
        check(len(rows) == 12, "expected two series")
        return {m: verify(part, m, digest=digest)
                for part, m in [(rows[:6], "long"), (rows[6:], "clean")]}
    return verify(rows, mode, digest=digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("weak", "pairs", "paths", "burst", "cut", "soak"))
    parser.add_argument("digest")
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--slots", type=int, choices=(1, 4), default=1)
    args = parser.parse_args()
    records = [json.loads(line) for file in args.files for line in file.read_text().splitlines()]
    print(json.dumps(compare(records, args.mode, args.digest, args.slots), indent=2))
