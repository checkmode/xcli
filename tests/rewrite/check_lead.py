"""Compare first bursts with and without an overlapping local echo."""
import argparse
import json
from pathlib import Path

from check_first_wave import ORDER as PROTOCOLS, trial, summarize
from check_native import latency
from check_rto import check

ORDER = "none 0 40 120 120 40 0 none 40 none 120 0".split()
READY = 120_000_000


def validate(row, protocol, lead):
    check("joint" not in row and row["lead"] == lead and row["ready_ns"] == READY, "wrong preparation schedule")
    run = trial(row, "wave", protocol)
    probe = row["probe_ns"]
    if lead == "none":
        check(probe == [], "unexpected preparation")
    else:
        planned = 0 if lead == "fault" else READY - int(lead)*1_000_000
        check(len(probe) == 3 and all(type(t) is int for t in probe)
              and planned <= probe[0] <= planned+10_000_000
              and probe[0] < probe[1] < probe[2] < READY+1_000_000_000, "bad echo timing")
    accepts = row["exit_accept_ns"]
    check(len(accepts) == 20 and all(type(t) is int for t in accepts)
          and accepts == sorted(accepts), "unexpected exit connection count or order")
    for i in range(0, 20, 4):
        points = [s["offsets_ns"] for s in row["samples"][i:i+4]]
        check(accepts[i] >= READY+min(t[2] for t in points)
              and all(a <= READY+h for a, h in zip(accepts[i:i+4], sorted(t[3] for t in points))),
              "unexpected exit accept before demand or after handler")
    first = run["values"][:4]
    for sample in first:
        sample["from_signal"] = round(sample["scheduled"] + READY/1e6, 6)
    return dict(lead=lead, first=first, repeat=run["values"][4:], usage=run["usage"],
                probe_ms=[round(t/1e6, 3) for t in probe])


def fault(rows):
    check(len(rows) == len(PROTOCOLS), "missing fault run")
    results = []
    for row, protocol in zip(rows, PROTOCOLS):
        run = validate(row, protocol, "fault")
        _, arrived, closed = row["probe_ns"]
        check(closed-arrived >= 600_000_000, "missing delayed close")
        check(row["outcome"] in ("eof", "reset", "timeout")
              and closed <= row["finished_ns"] < READY+1_000_000_000
              and (row["outcome"] != "timeout" or row["finished_ns"]-closed >= 249_000_000),
              "bad failure outcome")
        last = max(s["offsets_ns"][-1] for s in row["samples"][:4])+READY
        results.append(dict(protocol=protocol, outcome=row["outcome"], finished_ms=row["finished_ns"]/1e6,
                            closed_ms=closed/1e6, last_ms=last/1e6,
                            first_before_close=last < closed,
                            repeat=summarize(run["repeat"])["ttfb"]))
    return results


def compare(rows, protocol):
    check(protocol in ("socks", "http") and len(rows) == len(ORDER), "incomplete comparison")
    runs = [validate(row, protocol, lead) for row, lead in zip(rows, ORDER)]
    results = {}
    for lead in ORDER[:4]:
        group = [r for r in runs if r["lead"] == lead]
        results[lead] = dict(
            first=summarize([s for r in group for s in r["first"]]),
            repeat=summarize([s for r in group for s in r["repeat"]]),
            probe_ms=[r["probe_ms"] for r in group],
            cpu_s=[r["usage"]["total_cpu_s"] for r in group],
            peak_mib=[r["usage"]["sampled_peak_mib"] for r in group],
        )
    pairs = []
    for i in range(0, len(runs), 4):
        p95 = {r["lead"]: latency([s["from_signal"] for s in r["first"]])["p95"]
               for r in runs[i:i+4]}
        pairs.append(dict(p95_ms=p95, reduction_pct={
            k: round(100*(1-v/p95["none"]), 2) for k, v in p95.items() if k != "none"}))
    return dict(results=results, pairs=pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol", choices=("socks", "http", "fault"))
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.file.read_text().splitlines()]
    print(json.dumps(fault(rows) if args.protocol == "fault" else compare(rows, args.protocol), indent=2))
