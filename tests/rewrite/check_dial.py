"""Verify native Xray dialer trials against explicitly identified binaries."""
import argparse
import json
from pathlib import Path
from demand_schedule import schedule, group_schedule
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


def demand(rows, digest, *, predict=False, grouped=False):
    order = ("eager", "adaptive", "strict", "strict", "eager", "adaptive",
             "adaptive", "strict", "eager")
    if predict:
        order = ("eager", "adaptive", "predict", "predict", "eager", "adaptive",
                 "adaptive", "predict", "eager")
    if grouped:
        order = ("single", "eager", "adaptive", "adaptive", "single", "eager",
                 "eager", "adaptive", "single")
    check(len(rows) == len(order) and len(digest) == 64 and
          all(c in "0123456789abcdef" for c in digest), "incomplete demand trial")
    keys = ("hit", "miss", "prepared", "stale", "failed", "cut")
    results = []
    for row, arm in zip(rows, order):
        seed = (17, 43, 77)[len(results)//3] if predict or grouped else 0
        if predict or grouped:
            stages = (group_schedule if grouped else schedule)(seed)
            phases = [(name, len(offsets)) for name, _, offsets in stages]
            duration = stages[-1][1]
            check([s["offset_s"] for s in row["samples"]] ==
                  [t for _, _, offsets in stages for t in offsets], "changed schedule")
        else:
            phases = [("pairs", 8), ("sparse", 8), ("recovery", 8), ("dense", 40)]
            duration = 39
        check(row.get("group") == (arm if grouped else None)
              and row["demand"] == ("off" if grouped else arm), "policy mismatch")
        slots = 4 if grouped and arm != "single" else 1
        check(row.get("pattern", 0) == seed and row["digest"] == digest and row["meter"] == "mapped"
              and row["layer"] == "hysteria" and row["brutal_mbps"] == 60
              and row["reserve"] == "warm" and row["exit_rtt_ms"] == 40 and not row["direct"]
              and row["edge_loss"] == "0%" and row["throttles"] == row["soak"] == 0
              and duration-0.001 <= row["elapsed"] <= duration+1, "incorrect demand profile")
        samples = row["samples"]
        check(len(samples) == sum(n for _, n in phases) and len(row["snapshots"]) == 4, "missing samples")
        for i, s in enumerate(samples):
            sample(s, i+1)
            check(s["op"] == "e" and 0 < s["ttfb_ms"] <= s["ms"], "invalid timing")
        if grouped:
            usage = resources(row["resources"], len(phases), interval=1, names=("client", "core"))
        previous = dict.fromkeys(keys, 0)
        summary = {}
        lo = 0
        for (label, length), snapshot in zip(phases, row["snapshots"]):
            hi = lo+length
            stats = snapshot["stats"]
            check(snapshot["phase"] == label and set(stats) == set(keys)
                  and all(type(stats[k]) is int and stats[k] >= previous[k] for k in keys)
                  and stats["hit"] + stats["miss"] == hi
                  and 0 <= stats["prepared"]-stats["stale"]-stats["hit"] <= slots
                  and stats["failed"] == stats["cut"] == 0, "bad phase counters")
            times = [s["ttfb_ms"] for s in samples[lo:hi]]
            summary[label] = dict(events={k: stats[k]-previous[k] for k in keys},
                                  ttfb_ms=latency(times), mean_ms=round(sum(times)/len(times), 3))
            previous = stats
            lo = hi
        end = row["stats"]
        check(end == dict(previous, stale=end["stale"]) and 0 <= end["stale"]-previous["stale"] <= slots,
              "inconsistent final event counts")
        check(end["prepared"] == end["hit"]+end["stale"], "reserve did not drain")
        results.append(dict(arm=arm, seed=seed, phases=summary, stats=end,
                            **({"usage": usage} if grouped else {}),
                            mean_ms=round(sum(s["ttfb_ms"] for s in samples)/len(samples), 3),
                            total_dials=end["prepared"]+end["miss"],
                            ttfb_ms=latency([s["ttfb_ms"] for s in samples])))
    return results


def compare(rows, mode, digest, slots=1):
    if mode == "hy2-group":
        return demand(rows, digest, grouped=True)
    if mode in ("hy2-group-pairs", "hy2-group-cut", "hy2-group-weak", "hy2-group-soak", "hy2-group-single-soak"):
        limits = {"hy2-group-single-soak": (1,), "hy2-group-soak": (4,)}.get(mode, (1, 4, 4, 1, 1, 4))
        check(len(rows) == len(limits), "incomplete group trial")
        return [verify([r], mode, digest=digest, layer="hysteria", slots=n)
                for r, n in zip(rows, limits)]
    if mode in ("hy2-overlap", "hy2-overlap-soak"):
        one, four = digest.split(",")
        limits = (1, 4) if mode == "hy2-overlap-soak" else (1, 4, 4, 1, 1, 4)
        check(len(rows) == len(limits) and one != four, "expected matched binary pairs")
        return [verify([r], mode, digest=one if n == 1 else four, layer="hysteria", slots=n)
                for r, n in zip(rows, limits)]
    if mode in ("hy2-demand", "hy2-predict"):
        return demand(rows, digest, predict=mode == "hy2-predict")
    if mode in ("hy2-meter", "hy2-soak"):
        return verify(rows, mode, digest=digest, layer="hysteria")
    if mode == "burst":
        return burst(rows, digest, slots)
    if mode == "bounded-http":
        return verify(rows, "long", digest=digest, layer="hysteria", slots=4,
                      combined=True, sender="bounded", http=True)
    if mode in ("paths", "combined-paths", "ledger-paths", "bounded-paths"):
        check(len(rows) == 18, "missing path")
        combined = mode != "paths"
        return {layer: verify(rows[i*6:i*6+6], "long", digest=digest, layer=layer,
                              slots=4 if combined else 1, combined=combined,
                              sender={"ledger-paths": "ledger", "bounded-paths": "bounded"}.get(mode, "rapid"))
                for i, layer in enumerate(("hysteria", "reality", "websocket"))}
    if mode == "pairs":
        check(len(rows) == 12, "expected two series")
        return {m: verify(part, m, digest=digest)
                for part, m in [(rows[:6], "long"), (rows[6:], "clean")]}
    return verify(rows, mode, digest=digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("hy2-group", "hy2-group-soak", "hy2-group-single-soak", "hy2-group-pairs", "hy2-group-cut", "hy2-group-weak", "hy2-overlap-soak", "hy2-overlap", "hy2-predict", "hy2-demand", "hy2-meter", "hy2-soak", "weak", "pairs", "paths", "combined-paths", "ledger-paths", "bounded-paths", "bounded-http", "burst", "cut", "soak"))
    parser.add_argument("digest")
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--slots", type=int, choices=(1, 4), default=1)
    args = parser.parse_args()
    records = [json.loads(line) for file in args.files for line in file.read_text().splitlines()]
    print(json.dumps(compare(records, args.mode, args.digest, args.slots), indent=2))
