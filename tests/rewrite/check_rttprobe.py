"""Replay one-RTT pulses and measure sender bytes above the pre-pulse budget."""
import argparse
import json
from pathlib import Path
from check_grid import check, compare_modes, RATE

MODES = ("rttbase","rttprobe")
ORDER = tuple(MODES[int(i)] for i in "011001")
MS = 10**6
SECOND = 10**9


def replay(points, mode, changes):
    threshold = 101 if mode=="rttloose" else 102
    check(mode in (*MODES,"rttloose") and len(points)>=80, "short trace")
    last, rate, clean = -SECOND, RATE, False
    pending = (0,0)
    pulses = []
    for point in points:
        check(len(point)==13 and all(type(n) is int for n in point), "bad pulse data")
        t,base,delay,delivered,before,after,extra,duration,increment,sent,stop,elapsed,accepted = point
        check(last<t<15*SECOND and 0<base and base+delay>0 and delivered>0
              and before==rate and accepted in (0,1), "invalid transition")
        check((duration,increment)==pending, "unmatched probe")
        if duration:
            check(duration<=stop<=elapsed and sent>0 and abs(t-last-elapsed)<5*MS,
                  "invalid probe timing")
            check(accepted == (elapsed>=2*duration and delay<max(2*MS,base//24)
                               and delivered>=before*threshold//100 and before<RATE), "invalid confirmation")
            budget = increment*duration//SECOND
            check(budget<=16384 and budget<=before*4//1000, "oversized probe")
            crossing = any(last<=end and t>=begin for _,begin,end in changes)
            pulses.append(dict(start_ms=round(last/MS,3), duration_ms=round(duration/MS,3),
                               stop_ms=round(stop/MS,3), decision_ms=round(elapsed/MS,3),
                               budget=budget, sent=sent, excess=sent-before*stop//SECOND,
                               accepted=accepted, crossing=crossing,
                               delivery_pct=round(100*delivered/before,3),
                               delay_ok=delay<max(2*MS,base//24),
                               delivery_ok=delivered>=before*threshold//100,
                               delay_ms=round(delay/MS,3),
                               during=not crossing and any(a[2]<=last<b[1] for a,b in zip(changes[::2],changes[1::2])),
                               after=not crossing and any(b[2]<=last<b[2]+SECOND for b in changes[1::2])))
        else:
            check((sent,stop,elapsed,accepted)==(0,0,0,0), "unexpected probe result")
        prev = clean and t-last<=max(80*MS,2*base)*3//2
        clean = False
        if delay>max(8*MS,base//5):
            rate = max(RATE//10,before*55//100,min(before*92//100,delivered*94//100))
        elif delay<max(3*MS,base//12) and delivered>=before*7//10:
            clean = delay<max(MS,base//24) and delivered>=before*9//10
            step = before//4 if prev and clean else before//16
            if accepted:
                step = max(step,(RATE-before)//2)
            rate = min(RATE,before+step)
        expected = 0
        if mode in ("rttprobe","rttloose") and not duration and clean and rate<RATE*2//3 and 5*MS<=base<=250*MS:
            expected = min(rate//8,16384*SECOND//base,rate*4*MS//base)
        check(after==rate and extra==expected,"pulse decision mismatch")
        pending = (base,extra) if extra else (0,0)
        last = t
    check(not pending[0] and points[0][0]<SECOND and last>8*SECOND,"incomplete trace")
    return pulses


def audit(rows,profile,digest):
    report = compare_modes(rows,profile,digest,MODES,ORDER,((0,1),),lambda _:False,lambda m:m)
    for row,r in zip(rows,report["results"]):
        check(type(row["drift_ns"]) is int and abs(row["drift_ns"])<5*MS, "clock drift")
        r["pulses"] = replay(row["decisions"],row["control"],row["changes"])
        r["decisions"] = len(row["decisions"])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile")
    parser.add_argument("path",type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(line) for line in args.path.read_text().splitlines()],
                           args.profile,args.digest),indent=2))
