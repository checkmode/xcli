"""Audit one-turn priority with a shifted second capacity drop."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_delivery import delivery
from check_wave import check, latency, opens, summarize, trial

SHIFTS = {"turn-step":0, "turn-early-weak":-2, "turn-late-weak":2}
ORDER = ("fifo","first","first","fifo","fifo","first")


def audit(rows,profile,server,client):
    check(profile in SHIFTS and len(rows)==6, "incomplete comparison")
    check(all(len(v)==64 and all(c in "0123456789abcdef" for c in v)
              for v in (server,client)), "invalid digest")
    check(len({tuple(map(tuple,r["fresh"])) for r in rows})==6, "duplicate run")
    shift = SHIFTS[profile]
    results = []
    for row,mode in zip(rows,ORDER):
        check(row.get("control")=="bounded" and row.get("core_build") is True
              and row.get("compensation") is True and row.get("client")=="mihomo"
              and row.get("digest")==server and row.get("client_sha256")==client
              and row.get("turn")==mode and not {"window","outbound","upload_shift_s","flight_cap"}.intersection(row),
              "incorrect arm")
        stats = trial(row,"0.25%" if shift else "0%","cap",1,60)
        stats.update(**opens(row,False,timing=(6+shift/8,25)),delivery=delivery(row),mode=mode)
        waits = row["waits"]
        check(isinstance(waits,list) and len(waits)>=72, "missing queue records")
        for entry in waits:
            check(len(entry)==3 and all(type(n) is int and n>=0 for n in entry), "bad queue sample")
            ns,ahead,promoted=entry
            check(ns<20*10**9 and (promoted==0 or (promoted==1 and mode=="first" and ahead>0)),
                  "bad priority")
        stats["cross"]=[(b-a)/1e6 for a,b in row["fresh"][46+shift:48+shift]]
        results.append(stats)
    arms = {}
    for mode in ("fifo","first"):
        group=[i for i in results if i["mode"]==mode]
        arm=summarize(group)
        times=[v for i in group for w in i["windows"].values() for v in w["first"]]
        waits=[v for r in rows if r["turn"]==mode for v in r["waits"]]
        busy=[ns/1e6 for ns,ahead,_ in waits if ahead]
        arm.update(first_ms=latency(times),above_500=sum(v>500 for v in times),
                   cross=[median(i["cross"][k] for i in group) for k in (0,1)],
                   samples=len(waits),busy=len(busy),promoted=sum(p for _,_,p in waits),
                   wait_ms=latency([ns/1e6 for ns,_,_ in waits]),
                   busy_ms=latency(busy) if busy else None)
        arms[mode]=arm
    return dict(profile=profile,server=server,client=client,arms=arms,results=results)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile",choices=SHIFTS)
    parser.add_argument("path",type=Path)
    parser.add_argument("server")
    parser.add_argument("client")
    args=parser.parse_args()
    print(json.dumps(audit([json.loads(v) for v in args.path.read_text().splitlines()],
                           args.profile,args.server,args.client),indent=2))
