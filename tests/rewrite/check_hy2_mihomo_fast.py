"""Compare matched 200 Mbps downloads, including short requests from the idle peer."""
import json
from pathlib import Path
import sys
from check_hy2_mihomo_soak import (
    read, require, vector, numeric, STOCK, MIHOMO, check_probes, matched_count, latency,
)

BITS = 64*2**20*8/1e6


def check(data, arm, seed, profile=None, *, trial_hash=None):
    require(len(data)==4)
    head, solo, dual, end = data
    require(head.get("profile")==profile and ("profile" in head)==(profile is not None))
    require((arm=="start")==(trial_hash is not None))
    require(head["hashes"]==[trial_hash or STOCK,MIHOMO] and head["version"].startswith("Mihomo Meta v1.19.33 linux arm64 "))
    require(head["arm"]==arm and head["sender"]=={"stock":"force-brutal","start":"force-brutal","bbr":"bbr"}[arm])
    require((head["mode"], head["seed"], head["down"], head["up"], head["blocks"]) ==
            ("weak",seed,200,40,1024))
    require(vector(head["cold"],2,True) and vector(end["final"],2,True))
    good = replies = 0
    for count, row in enumerate((solo,dual),1):
        require(row["count"]==len(row["bulk"])==count)
        require(numeric(row["lag99"]) and numeric(row["end"]) and row["end"]>=3.5)
        require(vector(row["cpu"],3) and vector(row["peak"],3,True))
        require(15<=len(row["heart"])<=50 and all(vector(h,2,True) for h in row["heart"]))
        for key in ("drops","losses"):
            require(len(row[key])==2 and all(type(x) is int and x>=0 for x in row[key]))
        require(row["losses"][1]>0)
        for b in row["bulk"]:
            marks=b["marks"]
            require(numeric(b["delay"]) and vector(marks,64,True))
            require(all(x<y for x,y in zip(marks,marks[1:])))
            require(b["delay"]+marks[-1]<=row["end"]+.000001)
        good+=check_probes(row["probes"],30)
        require(type(row["replies"]) is int and max(good,replies)<=row["replies"]<=60*count)
        replies=row["replies"]
    require(type(end["replied"]) is int and replies<=end["replied"]<=120)
    return solo,dual


def phase(row):
    return dict(bulk=[(b["delay"],b["marks"][-1]) for b in row["bulk"]], probes=row["probes"])


def summary(row,n):
    p=phase(row)
    bulk=p["bulk"]
    dispatch=max([1000*d for d,_ in bulk]+[d for line in p["probes"] for d,t,k in line])
    both=[(d,t,k) for line in p["probes"] for d,t,k in line]
    peers=[[d+t for d,t,k in line[:n] if k] for line in p["probes"]]
    rates=[BITS/t for d,t in bulk]
    return dict(mbps=round(BITS*len(bulk)/max(d+t for d,t in bulk),3),
        users=[round(v,3) for v in rates],first_mib_ms=[round(b["marks"][0]*1000,2) for b in row["bulk"]],
        active=latency(peers[0]+peers[1]),per_user=list(map(latency,peers)),prefix=n,
        all=latency([d+t for d,t,k in both if k]),errors=sum(not k for d,t,k in both),
        partial=sum(0<k<16 for d,t,k in both),heart=latency([t for pair in row["heart"] for t in pair]),
        cpu=row["cpu"],peak=[round(r/2**20,2) for r in row["peak"]],drops=row["drops"],
        lag99=round(row["lag99"],3),dispatch=round(dispatch,3),late=row["lag99"]>=5 or dispatch>=50)


def compare(root,profiles=False):
    result=[]
    for seed in range(3):
        if profiles:
            groups={p:check(read(root/f"mhprofiler{seed}x{p}.log"),"bbr",seed,p)
                    for p in ("standard","conservative")}
        else:
            groups={arm:check(read(root/f"mhfastr{seed}x{arm}.log"),arm,seed) for arm in ("stock","bbr")}
        for i in range(2):
            n=matched_count([phase(rows[i]) for rows in groups.values()],30,.1)
            require(n>0)
            result.append(dict(seed=seed,count=i+1,**{arm:summary(rows[i],n) for arm,rows in groups.items()}))
    return result


if __name__=="__main__":
    require(sys.argv[2:] in ([],["--profiles"]))
    print(json.dumps(compare(Path(sys.argv[1]),bool(sys.argv[2:])),indent=2))
