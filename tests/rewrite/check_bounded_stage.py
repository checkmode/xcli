"""Reconcile paired, sustained and cross-path evidence from a single test core."""
import argparse
import json
from pathlib import Path
from statistics import median

import check_dial
from check_ledger import PAIRED, compare, sustain
from check_rto import check
from check_native import latency

SOAK = ("sustain-stock", "sustain-bounded")
PATHS = "bounded-paths"
HTTP = "bounded-http"
REPEAT = "paired-step-repeat"


def changes(a, b):
    return {k: round(100*(b[k]/v-1), 3) for k, v in a.items()}


def service(summary, times, cpu, peak):
    return dict(**times, down=summary["d"]["mbps"], up=summary["u"]["mbps"],
                cpu_s=cpu, peak_mib=peak)


def repeated_gain(rows):
    """Use exact durations for the three thresholds. All transfers have equal size."""
    check(len(rows) == 6, "expected three pairs")
    deltas, ratios = [], []
    for i in range(0, 6, 2):
        times = {}
        for row in rows[i:i+2]:
            fresh = latency([b-a for a, b in row["fresh"]])
            scheduled = latency([b-62_500_000-j*125_000_000 for j, (_, b) in enumerate(row["fresh"])])
            times[row["control"]] = dict(p95=fresh["p95"], scheduled_p95=scheduled["p95"],
                                         **{e["op"]: e["streams"][0][-1] for e in row["events"]})
        check(set(times) == {"stock", "bounded"}, "unmatched pair")
        a, b = times["stock"], times["bounded"]
        ratios.append({k: (a[k], b[k]) if k in ("d", "u") else (b[k], a[k]) for k in a})
        deltas.append({k: round(100*(n/d-1), 3) for k, (n, d) in ratios[-1].items()})
    return dict(changes_pct=deltas,
                p95_reduced_30=all(n*10 <= d*7 for n, d in (r["p95"] for r in ratios)),
                **{op+"_increased_50": all(n*2 >= d*3 for n, d in (r[op] for r in ratios))
                   for op in "du"})


def upload_gaps(rows):
    """Exclude setup, the first completed chunk and the final acknowledgement."""
    peaks, elapsed, tail = [], [], []
    for row in rows:
        points = row["events"][1]["streams"][0]
        chunks = points[2:-1]
        check(len(chunks) == 256, "expected 256 upload chunks")
        peaks.append(max(b-a for a, b in zip(chunks, chunks[1:])))
        elapsed.append(chunks[63])
        tail.append(chunks[-1]-chunks[63])
    return dict(over_100_ms=sum(t > 100_000_000 for t in peaks),
                peak_ms=[round(t/1e6, 3) for t in peaks],
                first_16_mib_ms=round(median(elapsed)/1e6, 3),
                last_48_mib_ms=round(median(tail)/1e6, 3))


def audit(directory, digest):
    seen = set()

    def read(name):
        rows = [json.loads(line) for line in (directory/(name+".jsonl")).read_text().splitlines()]
        for row in rows:
            # Reject a copied request series even if its treatment label changed.
            series = row["samples"] if name in (PATHS, HTTP) else row["fresh"]
            key = json.dumps(series, sort_keys=True)
            check(key not in seen, "repeated request series")
            seen.add(key)
        return rows

    paired = {}
    for profile in (*PAIRED, REPEAT):
        rows = read(profile)
        result = compare(rows, profile.removesuffix("-repeat"), digest)
        paired[profile] = dict(**repeated_gain(rows), arms={
            arm: dict(**service(r, r["first_ms"], r["cpu_s"], r["peak_mib"]),
                      upload=upload_gaps([row for row in rows if row["control"] == arm]),
                      drops=r["drops"]["40:"], above_500=r["over_500"])
            for arm, r in result["arms"].items()})

    continuous = {}
    for name in SOAK:
        rows = read(name)
        r = sustain(rows, name, digest)
        check(r["duration_s"] >= 1800 and r["cumulative"]["failed"] == 0, "incomplete soak")
        usage = r["usage"]
        continuous[name] = dict(**service(r["summary"], r["first_ms"], usage["total_cpu_s"],
                                          usage["sampled_peak_mib"]),
                                upload=upload_gaps(rows), duration_s=r["duration_s"], above_500=r["above_500"],
                                drops=r["summary"]["drops"]["40:"], exit=r["cumulative"],
                                final_fds=usage["final_fds"])

    paths = {}
    controls = check_dial.compare(read(PATHS), PATHS, digest)
    controls["hysteria-http"] = check_dial.compare(read(HTTP), HTTP, digest)
    for layer, result in controls.items():
        arms = {}
        for arm in ("stock", "warm"):
            group = [r for r in result["results"] if r["arm"] == arm]
            arms[arm] = dict(**{q: median(r["ttfb_ms"][q] for r in group) for q in ("p50", "p95", "p99")},
                             down=median(r["mbps"]["d"] for r in group),
                             up=median(r["mbps"]["u"] for r in group),
                             cpu_s=median(r["cpu_s"] for r in group),
                             peak_mib=max(r["peak_mib"] for r in group))
        paths[layer] = dict(arms=arms, p95_reduction_pct=result["p95_reduction_pct"],
                            changes_pct=changes(arms["stock"], arms["warm"]))
    return dict(digest=digest, paired=paired, continuous=continuous, paths=paths)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    print(json.dumps(audit(args.directory, args.digest), indent=2))
