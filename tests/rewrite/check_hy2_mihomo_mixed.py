"""Check the sibling listeners and ensure the delayed TCP queues carried traffic."""
import json
from pathlib import Path
import re
import sys

from check_hy2_mihomo_soak import (
    read, require, vector, numeric, STOCK, MIHOMO, check_probes, matched_count, latency, BITS,
)


def check(path,arm,seed):
    data=read(path)
    queues=re.findall(r"qdisc netem (20|30):[^\n]*delay 20(?:\.0+)?ms[^\n]*\n\s*Sent \d+ bytes (\d+) pkt \(dropped (\d+)",path.read_text())
    require(sorted(tag for tag,_,_ in queues)==["20","30"])
    require(all(int(packets)>160 and int(drops)==0 for _,packets,drops in queues))
    require(len(data)==6)
    head,*rows,end=data
    require(head["hashes"]==[STOCK,MIHOMO] and head["version"].startswith("Mihomo Meta v1.19.33 linux arm64 "))
    require(head["arm"]==arm and head["sender"]=={"stock":"force-brutal","bbr":"bbr"}[arm])
    require((head["mode"],head["seed"],head["order"])==("weak",seed,["reality","wss"]))
    require(vector(head["cold"],2,True) and vector(end["final"],2,True))
    require(check_probes([[v] for v in head["warm"]],1)==2)
    good=replies=2
    for i,r in enumerate(rows):
        require(r["index"]==i and numeric(r["lag99"]))
        require(vector(r["cpu"],5) and vector(r["peak"],5,True))
        require(len(r["heart"])==8 and all(vector(h,2,True) for h in r["heart"]))
        require(len(r["bulk"])==2 and all(vector(b,2) and b[1]>0 for b in r["bulk"]))
        good+=check_probes(r["probes"],40)
        require(type(r["replied"]) is int and max(good,replies)<=r["replied"]<=2+80*(i+1))
        replies=r["replied"]
    require(type(end["replied"]) is int and replies<=end["replied"]<=322)
    return rows


def timing(rows):
    dispatch=max([1000*d for r in rows for d,t in r["bulk"]]+
                 [d for r in rows for line in r["probes"] for d,t,k in line])
    lag=max(r["lag99"] for r in rows)
    return dict(late=lag>=5 or dispatch>=50,lag=round(lag,3),dispatch=round(dispatch,3))


def summary(rows,counts):
    result=dict(**timing(rows),
                cpu=round(sum(r["cpu"][0] for r in rows),3),
                peak=round(max(r["peak"][0] for r in rows)/2**20,2),
                heart=latency([t for r in rows for pair in r["heart"] for t in pair]))
    for offset,name in enumerate(("down","up")):
        total=sum(max(d+t for d,t in r["bulk"]) for r in rows[offset::2])
        result[name]=round(4*BITS/total,3)
    for i,path in enumerate(("reality","wss")):
        vals=[v for r in rows for v in r["probes"][i]]
        active=[d+t for r,n in zip(rows,counts,strict=True) for d,t,k in r["probes"][i][:n] if k]
        result[path]=dict(active=latency(active),n=len(active),all=latency([d+t for d,t,k in vals if k]),
                          errors=sum(k==0 for d,t,k in vals),partial=sum(0<k<16 for d,t,k in vals))
    return result


def compare(root):
    result=[]
    for seed in range(3):
        groups={arm:check(root/f"mhmixedr{seed}x{arm}.log",arm,seed) for arm in ("stock","bbr")}
        counts=[matched_count(pair,40,.1) for pair in zip(*groups.values())]
        require(min(counts)>0)
        result_row={arm:summary(rows,counts) for arm,rows in groups.items()}
        good=[i for i in range(len(counts))
              if all(not timing([rows[i]])["late"] for rows in groups.values())]
        result_row["on_time"]=good
        for arm,rows in groups.items():
            for j,path in enumerate(("reality","wss")):
                times=[d+t for i in good for d,t,k in rows[i]["probes"][j][:counts[i]] if k]
                result_row[arm][path]["sensitivity"]=latency(times)
        result.append(result_row)
    return result


if __name__=="__main__":
    print(json.dumps(compare(Path(sys.argv[1])),indent=2))
