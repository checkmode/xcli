"""Replay sender decisions and compare matched Hysteria2 recovery policies."""
import argparse
import json
from pathlib import Path

from check_grid import RATE, compare_modes, check

MODES = ("fbbase", "fbfast", "fback")
ORDER = tuple(MODES[int(i)] for i in "012120201")
MS = 10**6


def replay(points, mode):
    check(mode in MODES and len(points) >= 80, "missing decisions")
    prior, last, blocked, clean = RATE, -MS*1000, 0, False
    jumps = []
    rejected = 0
    for point in points:
        check(len(point) == 8 and all(type(x) is int for x in point), "bad decision")
        t, base, delay, delivered, before, after, remembered, jump = point
        check(last < t < 15*1000*MS and base > 0 and base+delay > 0 and delivered > 0
              and before == prior and jump in (0,1), "invalid sequence")
        if t-last > max(80*MS,2*base)*3//2:
            clean = False
            if remembered == 0:
                blocked = 0
        was_clean, clean, expected, large = clean, False, before, False
        if delay > max(8*MS,base//5):
            blocked = delivered
            expected = max(RATE//10,before*55//100,min(before*92//100,delivered*94//100))
        elif delay < max(3*MS,base//12) and delivered >= before*7//10:
            clean = delay < max(MS,base//24) and delivered >= before*9//10
            step = before//16
            if clean and was_clean:
                step = before//4
                if (RATE-before)//2 > step:
                    allowed = blocked > 0 and delivered >= blocked*11//10 and delivered >= before*95//100
                    if mode == "fbfast" or (mode == "fback" and allowed):
                        large = True
                        step = (RATE-before)//2
                    elif mode == "fback":
                        rejected += 1
            expected = min(RATE,before+step)
        check(after == expected and remembered == blocked and jump == large, "decision mismatch")
        if large:
            jumps.append(t)
        prior,last = after,t
    check(points[0][0] < 1000*MS and last > 8000*MS, "short trace")
    return dict(count=len(points), rejected=rejected, jumps=jumps)


def audit(rows, profile, digest):
    result = compare_modes(rows,profile,digest,MODES,ORDER,((0,1),(0,2),(1,2)),
                           lambda _: False, lambda m:m)
    for row,r in zip(rows,result["results"]):
        check(type(row["drift_ns"]) is int and abs(row["drift_ns"]) < 5*MS, "clock drift")
        data = replay(row["decisions"],row["control"])
        drops = row["changes"]
        data["during"] = sum(a[2] <= t < b[1] for t in data["jumps"]
                             for a,b in zip(drops[::2],drops[1::2]))
        data["after"] = sum(b[2] <= t < b[2]+1000*MS for t in data["jumps"] for b in drops[1::2])
        points = row["decisions"]
        data["responses"] = []
        for i, (t, base, delay, delivered, before, after, blocked, jump) in enumerate(points):
            if not jump:
                continue
            check(i+2 < len(points) and points[i+2][0]-t <= 250*MS, "incomplete response")
            following = points[i+1:i+3]
            data["responses"].append(dict(
                at_ms=round(t/MS,3), delay_ms=round(delay/MS,3),
                during=any(a[2] <= t < b[1] for a,b in zip(drops[::2],drops[1::2])),
                delivered_mbps=round(delivered*8/1e6,3),
                next_mbps=round(following[-1][3]*8/1e6,3),
                peak_delay_ms=round(max(p[2] for p in following)/MS,3),
                backed_off=any(p[5]<p[4] for p in following)))
        r["feedback"] = data
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile")
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(line) for line in args.path.read_text().splitlines()],
                           args.profile, args.digest), indent=2))
