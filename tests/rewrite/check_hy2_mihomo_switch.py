"""Verify the per-connection transition record and keep matched measurements."""
import json
from pathlib import Path
import sys
from check_hy2_mihomo_soak import phase_stats
from check_hy2_mihomo_start import idle, fast, STOCK, read, require, matched_count

BINARY="8e0024e36bdeba7f0fd1e23cfcd96c24980c83f80269588babda61bc58e38f7e"


def trace(row,confirm):
    require(row["confirm"] is confirm)
    histories={1:[],2:[]}
    for serial,kind,at,base,smooth,lost in row["events"]:
        require(type(serial) is int and serial in histories)
        require(all(type(v) is int and v>=0 for v in (at,base,smooth,lost)))
        past=histories[serial]
        if kind=="open":
            require(not past and at==base==smooth==lost==0)
        else:
            require(past and past[-1][0]!="switch" and at>=past[-1][1])
            require(lost>=4 or (base>0 and smooth-base>=max(12000,base/4)-1))
            if kind=="pending":
                require(confirm and len(past)==1 and lost<4)
            else:
                require(kind=="switch")
                if confirm and lost<4:
                    require(past[-1][0]=="pending")
        past.append([kind,at,base,smooth,lost])
    require(all(histories.values()))
    return [events[1:] for events in histories.values()]


def compare(root):
    arms=("instant","confirm")
    weak={arm:[] for arm in arms}
    high=[]
    traces=[]
    for seed in range(3):
        pair={}
        for arm in arms:
            row,events=read(root/f"mhswitchweakr{seed}x{arm}.log")
            require(row["sender"]=="force-brutal")
            idle.check(row,"weak","start",seed,dict(stock=STOCK,candidate=BINARY))
            weak[arm].append(row)
            *data,extra=read(root/f"mhswitchfastr{seed}x{arm}.log")
            pair[arm]=fast.check(data,"start",seed,trial_hash=BINARY)
            traces.append(dict(arm=arm,seed=seed,weak=trace(events,arm=="confirm"),
                               fast=trace(extra,arm=="confirm")))
        for i in (0,1):
            n=matched_count([fast.phase(v[i]) for v in pair.values()],30,.1)
            require(n>0)
            high.append({a:fast.summary(v[i],n) for a,v in pair.items()})
    summaries={a:idle.summarize(v,"weak") for a,v in weak.items()}
    for i,name in enumerate(("down","up")):
        phases={a:[r["phases"][i] for r in rows] for a,rows in weak.items()}
        counts=[matched_count(pair) for pair in zip(*phases.values())]
        require(min(counts)>0)
        for a,rows in phases.items():
            summaries[a][name]["matched"]=phase_stats(rows,counts)
    return dict(weak=summaries,fast=high,traces=traces)


if __name__=="__main__":
    print(json.dumps(compare(Path(sys.argv[1])),indent=2))
