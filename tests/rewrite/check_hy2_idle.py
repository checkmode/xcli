"""Summarize server keepalive observations, retaining every classified failure."""
import json
import math
from pathlib import Path
import sys

from check_hy2_fair import require
from hy2_idle_echo import check_echo

ARMS = ("active","stock","off","abort")


def finite(n):
    return type(n) in (float,int) and math.isfinite(n)


def check_packets(events, duration):
    last = -0.01
    for t, direction, size in events:
        require(finite(t) and last <= t <= duration+.01)
        require(type(direction) is int and direction in (0,1))
        require(type(size) is int and 28 < size <= 65535)
        last = t


def summarize(x, arm, stock, candidate):
    check_echo(x)
    require(x["arm"] == arm and x["keepalive"] is False and x["same_peer"] is True)
    require(x["sha256"] == stock and stock != candidate)
    require(x["server_sha"] == (stock if arm=="stock" else candidate))
    for key in ("idle","first","closed","observe"):
        require(finite(x[key]))
    require(x["second"] is None or finite(x["second"]))
    for key in ("rss","cpu"):
        require(len(x[key])==2 and all(finite(n) and n>=0 for n in x[key]))
    require(-x["idle"] <= x["closed"] <= x["observe"])
    require(x["observe"]-x["closed"] >= (23 if arm=="active" else 1))
    check_packets(x["packets"], x["idle"])
    check_packets(x["after_close"], x["observe"])
    quiet = [(d,n) for t,d,n in x["packets"] if 2 <= t < 40]
    return dict(first=x["first"],second=x["second"],failure=x["failure"],
                packets=[sum(d==i for d,n in quiet) for i in (0,1)],
                bytes=[sum(n for d,n in quiet if d==i) for i in (0,1)],
                closed_ms=round(x["closed"]*1000,2),
                observed_s=round(x["observe"],3),
                late=sum(t>=2 for t,d,n in x["after_close"]),
                cpu=x["cpu"],rss_mib=[round(n/2**20,2) for n in x["rss"]])


def long_summary(row, stock, candidate):
    require(row["hashes"]==[stock,candidate] and candidate!=stock)
    require(all(finite(row[k]) and row[k]>0 for k in ("idle","first","second")))
    require(row["idle"]>=180)
    events=row["packets"]
    check_packets(events,row["idle"])
    samples=row["samples"]
    require(len(samples)==7)
    for sample in samples:
        require(len(sample)==2 and all(finite(c) and c>=0 and finite(r) and r>0 for c,r in sample))
    for i in (0,1):
        require(all(a[i][0]<=b[i][0] for a,b in zip(samples,samples[1:])))
    return dict(second=row["second"],
                cpu=[round(samples[-1][i][0]-samples[0][i][0],3) for i in (0,1)],
                peak=[round(max(s[i][1] for s in samples)/2**20,2) for i in (0,1)],
                bins=[dict(packets=len(group),large=sum(n>=1200 for _,_,n in group),
                           bytes=[sum(n for _,d,n in group if d==i) for i in (0,1)])
                      for start in range(0,180,30)
                      for group in [[e for e in events if start<=e[0]<start+30]]])


def verify(root):
    hashes = dict(line.split() for line in (root/"build.log").read_text().splitlines()
                  if line.startswith(("stock ","candidate ")))
    seen=set()
    result={arm:[] for arm in (*ARMS,"long")}
    for arm in result:
        for i in range(3):
            name = f"holdlong{i}.log" if arm=="long" else f"srvhold{i}x{arm}.log"
            lines=(root/name).read_text().splitlines()
            require(lines.count("FINISHED")==1 and not any("Traceback" in l for l in lines))
            raw, = [l for l in lines if l.startswith("{")]
            require(lines.index(raw)<lines.index("FINISHED") and raw not in seen)
            seen.add(raw)
            result[arm].append(long_summary(json.loads(raw),**hashes) if arm=="long" else summarize(json.loads(raw),arm,**hashes))
    return result


if __name__=="__main__":
    print(json.dumps(verify(Path(sys.argv[1])),indent=2))
