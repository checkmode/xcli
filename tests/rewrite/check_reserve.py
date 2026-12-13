"""Validate single-use exit reserve trials, without assuming a speedup."""
import argparse
import json
import math
from pathlib import Path

from check_native import latency, resources, sample
from check_rto import check


def verify(rows, mode, *, digest=None, layer=None, slots=1, combined=False, sender="rapid", http=False):
    check(sender == "rapid" or (combined and sender in ("ledger", "bounded")), "wrong sender")
    check(not http or (combined and layer == "hysteria" and sender == "bounded"), "wrong HTTP control")
    native = digest is not None
    plain = layer is not None
    direct = layer == "reality"
    grouped = mode in ("hy2-group-pairs", "hy2-group-cut", "hy2-group-weak", "hy2-group-soak", "hy2-group-single-soak")
    overlap = grouped or mode in ("hy2-overlap", "hy2-overlap-soak")
    if combined:
        check(native and plain and mode == "long" and slots == 4, "wrong combined path")
    check(slots == 1 or ((overlap or combined) and slots == 4), "invalid reserve capacity")
    measured = overlap or mode in ("hy2-meter", "hy2-soak")
    if measured:
        check(layer == "hysteria" and native, "wrong meter profile")
    if plain:
        check(native and (mode == "long" or measured) and layer in ("hysteria", "reality", "websocket"),
              "invalid plain profile")
    soak = mode in ("soak", "hy2-soak", "hy2-overlap-soak", "hy2-group-soak", "hy2-group-single-soak")
    check(measured or mode in ("clean", "long", "cut") or (mode in ("soak", "weak") and native), "unknown reserve trial")
    seconds = 1800 if soak else 30
    count = seconds*4
    transfers = count//20
    if native:
        check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "invalid digest")
    order = ["cut"] if mode == "cut" else ["stock", "warm", "warm", "stock", "stock", "warm"]
    if soak:
        order = ["stock", "warm"]
    methods = []
    if measured:
        methods = ["stock", "append", "mapped"]
        if not soak:
            methods.extend(["mapped", "stock", "append", "append", "mapped", "stock"])
        order = ["stock" if m == "stock" else "warm" for m in methods]
    if overlap:
        order, methods = ["cut" if mode == "hy2-group-cut" else "warm"], ["mapped" if grouped else "append"]
    check(len(rows) == len(order), "incomplete comparison")
    results = []
    for row, arm in zip(rows, order):
        check(row.get("path_exit") == ("http-auth" if http else None), "unexpected fixed exit")
        if combined:
            check(row["path_sender"] == (sender if arm == "warm" else "stock") and
                  row["path_group"] == ("recovery" if arm == "warm" and not http else "off"), "wrong combined settings")
        else:
            check("path_sender" not in row and "path_group" not in row, "unexpected combined treatment")
        method = methods[len(results)] if measured else None
        check(row.get("meter") == method, "wrong event measurement")
        expected_group = ("single" if slots == 1 else "adaptive") if grouped else None
        check(row.get("group") == expected_group, "unexpected group admission policy")
        if native:
            check(row["digest"] == digest and row["soak"] == (1800 if soak else 0)
                  and "exit_rtt_ms" in row, "wrong trial binary or duration")
        else:
            check("digest" not in row, "supply the trial server digest")
        check(row.get("layer") == layer, "wrong path")
        if plain:
            check(row["direct"] is direct and row["brutal_mbps"] == (60 if layer == "hysteria" else None),
                  "wrong exit or rate")
        # Initial clean and fault records predate the configurable exit delay.
        check(row["reserve"] == arm and row.get("exit_rtt_ms", 20) == (0 if direct else 40 if mode in ("long", "weak", "soak") or measured else 20)
              and row["edge_loss"] == ("0.25%" if mode in ("weak", "hy2-group-weak") else "0%") and row["frequency"] == 4
              and row["early"] is (not plain) and row["mux"] == int(not plain) and row["throttles"] == 0
              and seconds <= row["elapsed"] <= seconds+5, "wrong workload or order")
        check(len(row["samples"]) == count and len(row["bulk"]) == transfers
              and row["bytes_per_transfer"] == 1048576, "incomplete workload")
        beats = row["heartbeat_ms"]
        check(len(beats) == seconds and all(0 < t <= 1000 for t in beats), "bad heartbeat")
        for i, s in enumerate(row["samples"]):
            sample(s, i+1)
            check(s["op"] == "e", "missing echo")
            if native:
                check(0 < s["ttfb_ms"] <= s["ms"], "invalid first byte")
        totals = dict(d=0, u=0)
        for i, s in enumerate(row["bulk"]):
            sample(s, i*20+1)
            check(s["op"] == "du"[i%2], "incorrect bulk order")
            totals[s["op"]] += s["ms"]
        counts = row["stats"]
        if arm == "stock" or direct or http:
            check(counts == {}, "unexpected reserve")
        else:
            check(set(counts) == {"hit", "miss", "stale", "prepared", "failed", "cut"}
                  and all(type(n) is int and n >= 0 for n in counts.values()), "bad counters")
            check(counts["hit"] + counts["miss"] == count+transfers+1 and counts["miss"] > 0
                  and 0 <= counts["prepared"] - counts["hit"] - counts["stale"] <= slots
                  and counts["failed"] == 0, "reserve accounting")
            if mode == "hy2-group-cut":
                # Each slot independently cuts every tenth preparation.
                # Up to nine uncut preparations may remain per slot.
                remaining = counts["prepared"] - counts["hit"] - counts["stale"]
                check(0 < counts["cut"] <= counts["stale"]+remaining
                      and 0 <= counts["prepared"]-10*counts["cut"] <= 9*slots,
                      "missing per-slot fault injection")
            elif arm == "cut":
                check(0 < counts["cut"] == counts["prepared"]//10
                      and counts["cut"] <= counts["stale"] < counts["miss"],
                      "missing stale fallback")
            else:
                check(counts["cut"] == 0, "unexpected injection")
        names = ("client", "core") if layer == "hysteria" else ("client", "core", "nginx")
        usage = resources(row["resources"], count, names=names)
        check(0 < row["fixture_cpu"] < math.inf and row["fixture_peak_kib"] > 0, "fixture cost")
        results.append(dict(
            arm=arm, stats=counts, ms=latency([s["ms"] for s in row["samples"]]),
            first_ms=row["samples"][0]["ms"], heartbeat_ms=latency(beats),
            mbps={op: round((transfers//2)*8*1048576/1000/ms, 3) for op, ms in totals.items()},
            fixture_cpu=row["fixture_cpu"], fixture_peak_kib=row["fixture_peak_kib"],
            cpu_s=usage["total_cpu_s"], peak_mib=usage["sampled_peak_mib"],
        ))
        if native:
            results[-1].update(
                ttfb_ms=latency([s["ttfb_ms"] for s in row["samples"]]),
                first_ttfb_ms=row["samples"][0]["ttfb_ms"],
                scheduled_ttfb_ms=latency([round(s["ttfb_ms"]+s["lag_ms"], 3) for s in row["samples"]]),
                usage=usage,
            )
        if measured:
            io = {}
            for name in names:
                io[name] = {}
                for key in ("write_calls", "write_bytes"):
                    values = [s[name][key] for s in row["resources"]]
                    check(all(type(v) is int and v >= 0 for v in values) and values == sorted(values)
                          and values[-1] > values[0], "invalid write counters")
                    io[name][key] = values[-1]-values[0]
            groups = {}
            for simultaneous in (True, False):
                times = [s["ttfb_ms"] for s in row["samples"]
                         if ((s["seq"]-1) % 20 == 0) == simultaneous]
                groups["together" if simultaneous else "separate"] = dict(
                    n=len(times), over200=sum(t > 200 for t in times), ms=latency(times))
            results[-1].update(meter=method, io=io, starts=groups)
            if overlap:
                results[-1].update(slots=slots, policy=expected_group, elapsed=row["elapsed"])
    reductions = []
    if overlap:
        return results[0]
    if measured:
        batches = []
        for i in range(0, len(results), 3):
            group = {r["meter"]: r for r in results[i:i+3]}
            batches.append({
                m: round(100*(1-group[m]["ttfb_ms"]["p95"]/group["stock"]["ttfb_ms"]["p95"]), 2)
                for m in ("append", "mapped")})
        return dict(mode=mode, results=results, p95_reduction_pct=batches)

    if mode != "cut":
        for i in range(0, len(order), 2):
            pair = {r["arm"]: r["ttfb_ms" if native else "ms"]["p95"] for r in results[i:i+2]}
            reductions.append(round(100*(1-pair["warm"]/pair["stock"]), 2))
    return dict(mode=mode, results=results, p95_reduction_pct=reductions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("clean", "long", "cut", "soak"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--digest", help="required for native exit trials")
    args = parser.parse_args()
    print(json.dumps(verify(list(map(json.loads, args.path.read_text().splitlines())), args.mode, digest=args.digest),
                     indent=2))
