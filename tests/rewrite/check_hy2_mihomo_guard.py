"""Validate paired pre-load, drop and switch timing, retaining late or absent transitions."""
import json
from pathlib import Path
import sys
from check_hy2_mihomo_soak import phase_stats
from check_hy2_mihomo_start import idle, fast, STOCK, read, require, matched_count

BINARY="a4a49101037201e549aeb52bb6278a95b4c66fbf164d97a0f0b702a6469dc63b"
ARMS=("instant","confirm")


def events(row,confirm,origin=None):
    require(row["confirm"] is confirm)
    opened={}
    pending=set()
    switched={}
    for serial,kind,at,base,smooth,lost in row["events"]:
        require(type(serial) is int and serial in (1,2))
        require(all(type(v) is int and v>=0 for v in (at,base,smooth,lost)))
        if kind=="open":
            require(serial not in opened and at>0 and base==smooth==lost==0)
            if origin is not None:
                require(0<origin-at<15000000)
            opened[serial]=at
            continue
        require(serial in opened and serial not in switched)
        require(lost>=4 or (base>0 and smooth-base>=max(12000,base/4)-1))
        if kind=="pending":
            require(confirm and serial not in pending)
            pending.add(serial)
        else:
            require(kind=="switch" and (not confirm or serial in pending))
            switched[serial]=dict(age_ms=round(at/1000,3),lost=lost,
                delta_ms=round((smooth-base)/1000,3),
                from_start_ms=None if origin is None else round((opened[serial]+at-origin)/1000,3))
    require(len(opened)==2)
    return dict(pending=sorted(pending),switches=[switched.get(i) for i in (1,2)])


def overflow(row):
    last=None
    drops=[]
    for k,total,peak,n in row["bins"]:
        require(all(type(v) is int for v in (k,total,peak,n)))
        require(total>0 and 0<=peak<=105000 and n>=0 and (last is None or k>last))
        if n:
            drops.append((k,n))
        last=k
    require(last is not None and last>=300)
    count=sum(n for k,n in drops)
    require(count<=row["drops"][1])
    return dict(first_ms=10*drops[0][0] if drops else None,discarded=count,
                first_500ms=sum(n for k,n in drops if 60<=k<110))


def after_switch(bins,switches):
    if any(v is None for v in switches):
        return None
    last=max(v["from_start_ms"] for v in switches)
    after=[(k*10,n) for k,_,_,n in bins if k*10>=last and n]
    return dict(last_bin_ms=after[-1][0] if after else None,
                packets=sum(n for at,n in after),
                after_restore=sum(n for at,n in after if at>=3000))


WINDOW="e8d9755c1af58a141e54212b44b6c24b863b459a902cb3b0832eff3222518c4a"


PROBE="4b34fde200e8959c71c2681b84d257313286e9ed8233aabc4e1c716974156fa2"


def check_probes(row,arm,trace,origin):
    require(row["early"] is (arm=="early"))
    rounds=dict(trace["rounds"])
    counts={1:0,2:0}
    out=[]
    for serial,index,cycle,at in row["probes"]:
        require(row["early"] and all(type(v) is int and v>=0 for v in (serial,index,cycle,at)))
        require(serial in rounds and rounds[serial]+8<=cycle<rounds[serial]+32)
        counts[serial]+=1
        require(counts[serial]==index<=6)
        when=None if origin is None else round((at-origin)/1000,3)
        if origin is not None:
            require(when>=trace["switches"][serial-1]["from_start_ms"])
        out.append([serial,index,cycle,when])
    trace["probes"]=out


def offered(bins):
    # Includes protocol headers and retransmissions. Never report this as application goodput.
    return [round(sum(n for k,n,_,_ in bins if start<=k<start+50)*16e-6,3)
            for start in (300,350,400,450)]


def sample(root,plan,seed,arm,windows):
    prefix="mhprobe" if windows=="probe" else "mhwindow" if windows else "mhguard"
    data=read(root/f"{prefix}{plan}r{seed}x{arm}.log")
    probe=data.pop() if windows=="probe" else None
    window=data.pop() if windows else None
    extra=data.pop()
    origin=data[0]["start_us"] if plan!="fast" else None
    trace=events(extra,bool(windows) or arm=="confirm",origin)
    if windows:
        check_window(window,"short" if windows=="probe" else arm,trace)
    if windows=="probe":
        check_probes(probe,arm,trace,origin)
        if plan=="step":
            trace["offered"]=offered(data[0]["bins"])
    return data,trace


def check_window(window,arm,trace):
    require(window["short"] is (arm=="short"))
    ids=[]
    for serial,count in window["rounds"]:
        require(type(serial) is int and type(count) is int and count>=0)
        ids.append(serial)
    require(sorted(ids)==[i for i,v in enumerate(trace["switches"],1) if v is not None])
    trace["rounds"]=window["rounds"]


def intervals(rows,counts):
    # Group by scheduled dispatch, never by response completion.
    out=[]
    for start,stop in ((0,600),(600,1600),(1600,3000),(3000,4000)):
        times=[]
        errors=0
        for row,n in zip(rows,counts,strict=True):
            for line in row["probes"]:
                for i,(delay,t,k) in enumerate(line[:n]):
                    if start<=i*125<stop:
                        if k:
                            times.append(delay+t)
                        else:
                            errors+=1
        out.append(dict(start=start,stop=stop,samples=len(times),errors=errors,ttfb=idle.latency(times)))
    return out


def profile(windows):
    if windows=="probe":
        return ("normal","early"),PROBE
    return (("default","short"),WINDOW) if windows else (ARMS,BINARY)


def affected(groups,traces,counts):
    # Compare only slots issued after both experimental connections reached
    # the probe condition. Keep the whole cohort separately for inference.
    starts=[]
    for trace,n in zip(traces,counts,strict=True):
        seen={}
        for serial,index,_,when in trace["probes"]:
            if index==1:
                seen[serial]=when
        start=next((i for i in range(n) if len(seen)==2 and i*125>=max(seen.values())),n)
        starts.append(start)
    result=dict(first_indices=starts)
    for arm,phases in groups.items():
        times=[]
        errors=0
        for p,i,n in zip(phases,starts,counts,strict=True):
            for line in p["probes"]:
                for d,t,k in line[i:n]:
                    if k:
                        times.append(d+t)
                    else:
                        errors+=1
        result[arm]=dict(ttfb=idle.latency(times),samples=len(times),errors=errors)
    return result


def load_test(root,plan,windows=False):
    arms,binary=profile(windows)
    rows={arm:[] for arm in arms}
    result={}
    for arm in arms:
        traces=[]
        for seed in range(3):
            (row,),trace=sample(root,plan,seed,arm,windows)
            require(row["sender"]=="force-brutal" and row["plan"]==plan)
            idle.check(row,"weak","start",seed,dict(stock=STOCK,candidate=binary))
            if plan=="step":
                trace["queue"]=overflow(row)
                trace["after"]=after_switch(row["bins"],trace["switches"])
            traces.append(trace)
            rows[arm].append(row)
        result[arm]=dict(idle.summarize(rows[arm],"weak"),traces=traces)
    for i,key in enumerate(("down","up")):
        groups={arm:[v["phases"][i] for v in tests] for arm,tests in rows.items()}
        counts=[matched_count(pair) for pair in zip(*groups.values())]
        require(min(counts)>0)
        if windows=="probe" and plan=="step" and key=="down":
            result["diagnostic"]=affected(groups,result["early"]["traces"],counts)
        for arm,phases in groups.items():
            result[arm][key]["matched"]=phase_stats(phases,counts)
            if windows and plan=="step" and key=="down":
                result[arm][key]["intervals"]=intervals(phases,counts)
    return result


def compare(root,windows=False):
    arms,binary=profile(windows)
    high=[]
    for seed in range(3):
        pair={}
        traces={}
        for arm in arms:
            data,traces[arm]=sample(root,"fast",seed,arm,windows)
            pair[arm]=fast.check(data,"start",seed,trial_hash=binary)
        for i in (0,1):
            n=matched_count([fast.phase(v[i]) for v in pair.values()],30,.1)
            require(n>0)
            high.append(dict(traces=traces,**{a:fast.summary(v[i],n) for a,v in pair.items()}))
    return dict(fast=high,step=load_test(root,"step",windows),steady=load_test(root,"steady",windows))


if __name__=="__main__":
    require(sys.argv[2:] in ([],["--windows"],["--probe"]))
    print(json.dumps(compare(Path(sys.argv[1]),"probe" if "--probe" in sys.argv else bool(sys.argv[2:])),indent=2))
