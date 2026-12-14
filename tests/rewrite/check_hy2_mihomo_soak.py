"""Review two-user HY2 results without pooling independent links or hiding late work."""
import json
from pathlib import Path
from statistics import median
import sys

from check_hy2_mihomo_idle import BITS, MIHOMO, numeric, latency, pct, require

STOCK="0263bd5bac2329ba421e59a04f989fedaf2937a66531626c7b7d7ada7120890c"


def read(path):
    lines=path.read_text().splitlines()
    require(lines.count("FINISHED")==1 and not any("Traceback" in l or "Exception" in l for l in lines))
    require(not any(l.startswith("{") for l in lines[lines.index("FINISHED"):]))
    return [json.loads(l) for l in lines if l.startswith("{")]


def vector(a,n,positive=False):
    return len(a)==n and all(numeric(v) and (not positive or v>0) for v in a)


def check_phase(p):
    require(len(p["bulk"])==len(p["probes"])==2)
    require(all(vector(b,2) and b[1]>0 for b in p["bulk"]))
    return check_probes(p["probes"],32)


def check_probes(lines,count):
    require(len(lines)==2)
    replies=0
    for line in lines:
        require(len(line)==count)
        for d,t,n in line:
            require(numeric(d) and type(n) is int and 0<=n<=16)
            if n:
                require(numeric(t) and t>0)
                replies+=1
            else:
                require(t in ("EOFError","BrokenPipeError","ConnectionResetError","TimeoutError"))
    return replies


def validate(data,arm):
    require(len(data)==62)
    head,*rows,end=data
    require(head["hashes"]==[STOCK,MIHOMO] and head["version"].startswith("Mihomo Meta v1.19.33 linux arm64 "))
    require(head["arm"]==arm and head["sender"]=={"stock":"force-brutal","bbr":"bbr"}[arm])
    require((head["mode"],head["seed"],head["period"],head["count"],head["offset"])==("weak",73,30,60,13))
    require(vector(head["cold"],2,True))
    replies=good=0
    for i,r in enumerate(rows):
        require(r["index"]==i and numeric(r["elapsed"]) and 29.6<=r["elapsed"]-30*i<30.5)
        require(len(r["phases"])==2 and len(r["heart"])==2 and numeric(r["lag99"]))
        for line in r["heart"]:
            require(len(line)==60 and all(vector(x,2) and x[1]>0 for x in line))
        for key in ("drops","losses"):
            require(len(r[key])==2 and all(type(x) is int and x>=0 for x in r[key]))
        require(vector(r["cpu"],3) and vector(r["rss"],3,True) and vector(r["peak"],3,True))
        good+=sum(check_phase(p) for p in r["phases"])
        require(type(r["replied"]) is int and max(good,replies)<=r["replied"]<=128*(i+1))
        replies=r["replied"]
    require(vector(end["final"],2,True) and numeric(end["elapsed"]) and end["elapsed"]>=1800)
    require(type(end["replied"]) is int and replies<=end["replied"]<=7680)
    require(all(sum(r["losses"][i] for r in rows)>0 for i in range(2)))
    return rows


def dispatch(r):
    return max([d for p in r["phases"] for line in p["probes"] for d,t,n in line]+
               [1000*d for p in r["phases"] for d,s in p["bulk"]])


def timing_ok(r):
    return r["lag99"]<5 and dispatch(r)<50


def matched_count(phases,count=32,period=.125):
    # Select one continuous prefix dispatched before every transfer completed.
    finish=min(o+t for p in phases for o,t in p["bulk"])
    return next((k for k in range(count) if any(k*period+line[k][0]/1000>=finish
                for p in phases for line in p["probes"])),count)


def phase_stats(phases,counts,bits=BITS):
    by_user=[[],[]]
    errs=partial=matched_errors=0
    all_times=[]
    for p,count in zip(phases,counts,strict=True):
        for i,line in enumerate(p["probes"]):
            for k,(d,t,n) in enumerate(line):
                if n:
                    partial+=int(n<16)
                    all_times.append(d+t)
                    if k<count:
                        by_user[i].append(d+t)
                else:
                    errs+=1
                    matched_errors+=int(k<count)
    rates=[[bits/t for d,t in p["bulk"]] for p in phases]
    fair=[sum(pair)**2/(2*sum(x*x for x in pair)) for pair in rates]
    total=[max(d+t for d,t in p["bulk"]) for p in phases]
    times=by_user[0]+by_user[1]
    return dict(active=latency(times),all=latency(all_times),per_user=list(map(latency,by_user)),
                samples=len(times),errors=errs,matched_errors=matched_errors,partial=partial,
                slow=sum(v>500 for v in times),mbps=round(len(total)*2*bits/sum(total),3),
                user_mbps=[round(len(phases)*bits/sum(p["bulk"][i][1] for p in phases),3) for i in range(2)],
                worst_single=round(min(map(min,rates)),3),worst_pair=round(min(fair),5),
                median_pair=round(median(fair),5),min_count=min(counts))


def stats(rows,counts):
    def mem(group,key,op):
        return [round(op(r[key][i] for r in group)/2**20,2) for i in range(3)]
    beat=[(d,t) for r in rows for line in r["heart"] for d,t in line]
    return dict(windows=len(rows),late=[r["index"] for r in rows if not timing_ok(r)],
        max_beat_dispatch=max(d for d,t in beat),max_lag=max(r["lag99"] for r in rows),max_dispatch=round(max(map(dispatch,rows)),3),
        heartbeat=latency([d+t for d,t in beat]),wire=latency([t for _,t in beat]),
        slow_beats=sum(d+t>500 for d,t in beat),max_beat=round(max(d+t for d,t in beat),3),
        cpu=[round(sum(r["cpu"][i] for r in rows),3) for i in range(3)],
        rss_peak=mem(rows,"peak",max),first5=mem(rows[:10],"rss",median),last5=mem(rows[-10:],"rss",median),
        drops=[sum(r["drops"][i] for r in rows) for i in range(2)],
        losses=[sum(r["losses"][i] for r in rows) for i in range(2)],
        **{label:phase_stats([r["phases"][i] for r in rows],[counts[r["index"]][i] for r in rows])
           for i,label in enumerate(("down","up"))})


def compare(stock,bbr):
    a,b=validate(stock,"stock"),validate(bbr,"bbr")
    require(len({tuple(x["heart"][0][k][1] for k in range(60)) for x in a+b})==120)
    counts=[[matched_count([x["phases"][j],y["phases"][j]]) for j in (0,1)] for x,y in zip(a,b)]
    good=[i for i in range(60) if timing_ok(a[i]) and timing_ok(b[i])]
    return {name:dict(all=stats(rows,counts),
                      sensitivity=stats([rows[i] for i in good],counts) if good else None,
                      blocks=[stats(rows[i:i+10],counts) for i in range(0,60,10)])
            for name,rows in (("stock",a),("bbr",b))}


if __name__=="__main__":
    print(json.dumps(compare(*map(read,map(Path,sys.argv[1:]))),indent=2))
