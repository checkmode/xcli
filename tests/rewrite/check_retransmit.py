"""Join complete QUIC download ranges across loss, retry and receive callbacks."""
import argparse
import json
from collections import defaultdict
from pathlib import Path

from check_timeline import PROFILES, MS, SECOND, check, audit as timeline

MIB = 1024**2


def join(events, stages):
    check(set(events)=={"client","server"}, "wrong endpoints")
    by_range = defaultdict(lambda: defaultdict(list))
    totals = [0]*5
    inside = [0]*5
    for side,kinds in (("server",(1,2)),("client",(3,4))):
        last = 0
        for record in events[side]:
            check(len(record)==6 and all(type(v) is int for v in record), "bad retry record")
            kind,start,end,stamp,prior,depth = record
            check(kind in kinds and 0<=start<end<=65*MIB and last<=stamp<20*SECOND
                  and 0<=prior<stamp and depth>=0, "bad retry sequence")
            check(kind==1 or (not depth and not prior), "unexpected metadata")
            last = stamp
            totals[kind] += 1
            if MIB<=start and end<=60*MIB:
                inside[kind] += 1
                by_range[start,end][kind].append((stamp,prior,depth))
    # Partition each receiver hole by original lost ranges, then by retry
    # fragments. Exclude ambiguous overlaps, duplicates and repeat loss.
    index = defaultdict(list)
    for (start,end),group in by_range.items():
        for kind,entries in group.items():
            for entry in entries:
                index[kind].append((start,end,*entry))

    def partition(kind,left,right):
        pieces = sorted(v for v in index[kind] if v[0]<right and v[1]>left)
        cursor = left
        for a,b,*_ in pieces:
            if a!=cursor:
                return []
            cursor = b
        return pieces if cursor==right else []

    matches = []
    for start,end,gap,_,_ in index[3]:
        if len(partition(3,start,end))!=1:
            continue
        lost = partition(1,start,end)
        retries = partition(2,start,end)
        fills = partition(4,start,end)
        if not lost or not retries or [v[:2] for v in retries]!=[v[:2] for v in fills]:
            continue
        parts = []
        for (a,b,retry,_,_),(_,_,fill,_,_) in zip(retries,fills):
            parent = next((v for v in lost if v[0]<=a<b<=v[1]),None)
            if not parent or not parent[3] or fill<retry:
                break
            _,_,loss,first,depth = parent
            check(first<=loss<=retry<=fill and first<=gap<=fill, "reversed callbacks")
            parts.append(dict(first=first,loss=loss,retry=retry,fill=fill,depth=depth))
        if len(parts)!=len(fills):
            continue
        critical = max(parts,key=lambda p:p["fill"])
        matches.append(dict(start=start,end=end,gap=gap,frames=len(lost),
                            fragments=len(fills),**critical))
    # Associate only a unique, temporally matching hole closure at a lower offset.
    slow = linked = 0
    for i,(arrival,ready) in enumerate(zip(stages["arrived"],stages["ready"]),1):
        offset = i*65536
        if not MIB<=offset<=60*MIB or ready-arrival<10*MS:
            continue
        slow += 1
        candidates = [m for m in matches if m["end"]<offset and m["gap"]<=arrival
                      and 0<=ready-m["fill"]<=MS]
        if len(candidates)==1:
            linked += 1
    return dict(totals=totals[1:],inside=inside[1:],matches=matches,slow=slow,linked=linked)


def audit(rows, profile, digest):
    report = timeline(rows,profile,digest)
    for row,r in zip(rows,report["results"]):
        r["retry"] = join(row["retry"],row["stages"])
        if profile.endswith("weak"):
            check(r["retry"]["matches"], "no matched weak-link frames")
    return report


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile",choices=PROFILES)
    parser.add_argument("path",type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(line) for line in args.path.read_text().splitlines()],
                           args.profile,args.digest),indent=2))
