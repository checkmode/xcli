"""Compare capped recovery with bounded pacing using whole and partial transfers."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_wave import opens, check, latency, compare, recovery


def fastest(chunks, n=32):
    # Count only complete 256 KiB intervals. Buffered reads can exceed line rate.
    elapsed = min(b-a for a, b in zip(chunks, chunks[n:]))
    return round(n*256*1024*8*1000/elapsed, 3)


def audit(rows, profile, digest):
    check(profile in ("step", "weak", "steady"), "unknown profile")
    check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "bad digest")
    check(all(r["digest"] == digest and r.get("core_build") is True and r.get("compensation") is True
              and "window" not in r and "outbound" not in r for r in rows), "wrong core")
    check(len({tuple(map(tuple, r["fresh"])) for r in rows}) == 6, "missing independent series")
    report = compare(rows, "0.25%" if profile == "weak" else "0%", mode="cap",
                     controller="ceiling", baseline="bounded")
    report.update(profile=profile, digest=digest)
    for row, r in zip(rows, report["results"]):
        streams = row["events"][0]["streams"]
        r.update(control=row["control"], **opens(row, profile == "steady"),
                 fastest_8mib_mbps=fastest(streams[0][2:-1]), recovery=recovery(streams,row["changes"]))
    for arm, c in zip(report["arms"], ("bounded", "ceiling")):
        group = [r for r in report["results"] if r["control"] == c]
        times = [v for r in group for w in r["windows"].values() for v in w["first"]]
        arm.update(control=c, first_ms=latency(times), above_500=sum(t>500 for t in times),
                   fastest_8mib_mbps=median(r["fastest_8mib_mbps"] for r in group),
                   chunks_first_second=[median(r["recovery"][i]["one_second"] for r in group)
                                        for i in range(len(group[0]["recovery"]))])
    for i, pair in enumerate(report["gain_pct"]):
        times = {r["control"]:r["first_ms"]["p95"] for r in report["results"][2*i:2*i+2]}
        pair["p95_reduction"] = round(100*(1-times["ceiling"]/times["bounded"]),2)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile")
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(line) for line in args.path.read_text().splitlines()],
                           args.profile, args.digest), indent=2))
