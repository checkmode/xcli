"""Audit matched 60 Mbps runs through a temporary downstream capacity drop."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_flow import TICK, compare, latency, check

PROFILES = ("step", "step-weak", "steady", "fixed", "fixed-weak")
SECOND = 10**9


def phases(row, steady):
    changes = row["changes"]
    check(len(changes) == (0 if steady else 2), "missing or unexpected rate changes")
    for (target, start, end), (rate, offset) in zip(changes, ((35, 2), (100, 6))):
        check(target == rate and type(start) is int and type(end) is int
              and offset*SECOND <= start < end < offset*SECOND+100_000_000,
              "wrong schedule")
    down = row["events"][0]
    chunks = down["streams"][0][2:-1]
    check(chunks[-1] > 9*SECOND, "transfer finished before recovery window")
    windows = {}
    for name, start, stop in (("before", 0.5, 2), ("during", 2.25, 6),
                              ("rebound", 6.25, 7.25), ("after", 7.25, 9)):
        left, right = int(start*SECOND), int(stop*SECOND)
        echoes = [round((b-a)/1e6, 3) for a, b in down["beats"] if left <= a < right]
        # A stalled echo can delay later dispatches. Keep every scheduled tick
        # in its original window, including the time spent waiting to send.
        scheduled = [round((b-i*TICK)/1e6, 3) for i, (_, b) in enumerate(down["beats"])
                     if left <= i*TICK < right]
        check(len(scheduled) == int(4*(stop-start)), "missing scheduled probes")
        count = sum(left <= t < right for t in chunks)
        windows[name] = dict(echo_ms=echoes, scheduled_ms=scheduled, chunks=count,
                             mbps=round(count*256*1024*8/1e6/(stop-start), 3))
    return windows


def audit(rows, profile, digest):
    check(profile in PROFILES, "unknown profile")
    check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)
          and all(r["digest"] == digest for r in rows), "wrong trial binary")
    check(all("fresh" not in r for r in rows), "unexpected fresh opens")
    compensation = not profile.startswith("fixed")
    check(all(r.get("compensation", True) is compensation for r in rows), "wrong compensation")
    report = compare(rows, "0.25%" if profile.endswith("weak") else "0%", mode="cap", controller=True)
    report.update(profile=profile, digest=digest, compensation=compensation)
    for row, result in zip(rows, report["results"]):
        result.update(control=row["control"], windows=phases(row, profile == "steady"))
    for name, arm in zip(("stock", "adaptive"), report["arms"]):
        group = [r["windows"] for r in report["results"] if r["control"] == name]
        arm.update(control=name, windows={k: dict(
            echo_ms=latency([b for v in group for b in v[k]["echo_ms"]]),
            starts=sum(len(v[k]["echo_ms"]) for v in group),
            scheduled_ms=latency([b for v in group for b in v[k]["scheduled_ms"]]),
            mbps=median(v[k]["mbps"] for v in group)) for k in group[0]})
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(line) for line in args.path.read_text().splitlines()],
                           args.profile, args.digest), indent=2))
