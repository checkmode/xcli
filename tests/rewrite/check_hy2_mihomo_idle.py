"""Validate three independent Mihomo pairs per server arm and load profile."""
import json
import math
from pathlib import Path
import sys

from check_hy2_fair import pct, require
from check_hy2_idle import check_packets

ARMS=("active","stock","off")
MIHOMO="8c73570d9a5f388bc2f58eee0b347ccfab84fb3cf1a0f8f2cf5eac7005fbcdc0"
BITS=12*2**20*8/1e6


def numeric(n):
    return type(n) in (int,float) and math.isfinite(n) and n>=0


def latency(values):
    return [round(pct(values,q),2) for q in (50,95,99)] if values else []


def check(row, mode, arm, seed, hashes):
    require((row["mode"],row["arm"],row["seed"])==(mode,arm,seed))
    require(row["version"].startswith("Mihomo Meta v1.19.33 linux arm64 "))
    require(row["hashes"]==[hashes["stock" if arm in ("stock","bbr","reno") else "candidate"],MIHOMO])
    if arm in ("bbr","reno") or "sender" in row:
        require(row["sender"] == (arm if arm in ("bbr","reno") else "force-brutal"))
    require(len(row["cold"])==2 and all(numeric(n) and n>0 for n in row["cold"]))
    require(len(row["cpu"])==len(row["rss"])==3)
    require(all(numeric(n) for n in row["cpu"]+row["rss"]) and min(row["rss"])>0)
    if mode=="idle":
        require(numeric(row["idle"]) and row["idle"]>=45 and len(row["echo"])==2)
        require(all((numeric(n) and n>0) or n in ("EOFError","BrokenPipeError","ConnectionResetError","TimeoutError")
                    for n in row["echo"]))
        check_packets(row["packets"],row["idle"])
        return
    require(len(row["phases"])==2 and numeric(row["lag99"]))
    require(len(row["drops"])==len(row["injected"])==2)
    require(all(type(n) is int and n>=0 for n in row["drops"]+row["injected"]))
    require(min(row["injected"])>0 if mode=="weak" else not any(row["injected"]))
    successes=0
    for phase in row["phases"]:
        require(len(phase["bulk"])==len(phase["probes"])==2 and len(phase["heart"])==10)
        for pair in phase["heart"]:
            require(len(pair)==2 and all(numeric(n) and n>0 for n in pair))
        for (offset,seconds),line in zip(phase["bulk"],phase["probes"]):
            require(numeric(offset) and numeric(seconds) and seconds>0 and len(line)==32)
            for d,t,n in line:
                require(numeric(d) and type(n) is int and 0<=n<=16)
                if n:
                    require(numeric(t) and t>0)
                    successes+=1
                else:
                    require(t in ("EOFError","BrokenPipeError","ConnectionResetError","TimeoutError"))
    require(successes<=row["replies"]<=128)


def summarize(rows,mode):
    result=dict(cold=latency([n for r in rows for n in r["cold"]]),
                cpu=[round(sum(r["cpu"][i] for r in rows),3) for i in range(3)],
                end_rss=[round(max(r["rss"][i] for r in rows)/2**20,2) for i in range(3)])
    if mode=="idle":
        result["echo"]=[r["echo"] for r in rows]
        result["bytes"]=[[sum(n for t,d,n in r["packets"] if 2<=t<45 and d==i)
                          for i in range(2)] for r in rows]
        return result
    result.update(lag=max(r["lag99"] for r in rows),
                  drops=[sum(r["drops"][i] for r in rows) for i in range(2)],
                  loss=[sum(r["injected"][i] for r in rows) for i in range(2)])
    for index,label in enumerate(("down","up")):
        phases=[r["phases"][index] for r in rows]
        times=[[d+t for line in p["probes"] for d,t,n in line if n] for p in phases]
        dispatch=max(d for p in phases for line in p["probes"] for d,t,n in line)
        delays=[o*1000 for p in phases for o,s in p["bulk"]]
        result[label]=dict(ttfb=latency(sum(times,[])),by_run=list(map(latency,times)),
            errors=192-sum(map(len,times)),dispatch=max(dispatch,*delays),
            partial=sum(0<n<16 for p in phases for line in p["probes"] for d,t,n in line),
            overlap=min(min(o+s for o,s in p["bulk"])-max(k*.125+d/1000
                for line in p["probes"] for k,(d,t,n) in enumerate(line)) for p in phases),
            hearts=latency([n for p in phases for pair in p["heart"] for n in pair]),
            per_user=[[round(BITS/s,3) for o,s in p["bulk"]] for p in phases],
            effective=round(6*BITS/sum(max(o+s for o,s in p["bulk"]) for p in phases),3))
    return result


def verify(root):
    hashes=dict(s.split() for s in (root/"build.log").read_text().splitlines()
                if s.startswith(("stock ","candidate ")))
    require(hashes["stock"]!=hashes["candidate"])
    out={}
    seen=set()
    for mode in ("clean","weak","idle","cc-clean","cc-weak"):
        sender=mode.startswith("cc-")
        prefix="mhcc" if sender else "mhhold"
        profile=mode.removeprefix("cc-")
        out[mode]={}
        for arm in (("stock","bbr","reno") if sender else ARMS):
            rows=[]
            for seed in range(3):
                lines=(root/f"{prefix}{profile}r{seed}x{arm}.log").read_text().splitlines()
                require(lines.count("FINISHED")==1 and not any("Traceback" in s for s in lines))
                raw,=[s for s in lines if s.startswith("{")]
                require(lines.index(raw)<lines.index("FINISHED"))
                row=json.loads(raw)
                require(("sender" in row) == sender)
                check(row,profile,arm,seed,hashes)
                key=tuple(row["cold"])
                require(key not in seen)
                seen.add(key)
                rows.append(row)
            out[mode][arm]=summarize(rows,profile)
    return out


if __name__=="__main__":
    print(json.dumps(verify(Path(sys.argv[1])),indent=2))
