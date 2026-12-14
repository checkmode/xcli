"""Compare two stock HY2 senders over uninterrupted, shared-link client sessions."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from hy2_mihomo_idle import run, resources, probe, transfer, now, wait_until, sentinel, pct, require

PERIOD=30
COUNT=60
UPLOAD=13


def echoes(stream,origin,index):
    samples=[]
    for k in range(60):
        due=origin+k*.5
        wait_until(due)
        delay=1000*(now()-due)
        reply=sentinel(stream,10000+index*60+k)
        samples.append([round(delay,3),reply])
    return samples


def emit(record):
    print(json.dumps(record,separators=(",",":")),flush=True)


def exercise(header,group,streams,ports,initial,link,target):
    emit(dict(header,count=COUNT,period=PERIOD,offset=UPLOAD))
    with ThreadPoolExecutor(max_workers=48) as pool:
        start=now()+.25
        link.origin=start
        last=resources(group)
        for index in range(COUNT):
            origin=start+index*PERIOD
            wait_until(origin-.05)
            link.lag=[]
            drops=link.drops.copy()
            losses=link.injected.copy()
            peak=[0]*3
            beats=[pool.submit(echoes,s,origin,index) for s in streams]
            phases=[]
            for up,offset in enumerate((0,UPLOAD)):
                due=origin+offset
                wait_until(due-.05)
                bulk=[pool.submit(transfer,p,due,up) for p in ports]
                tests=[[],[]]
                k=0
                stop=origin+(UPLOAD-.1 if not up else PERIOD-.35)
                while now()<stop:
                    if link.task.done():
                        link.task.result()
                    require(all(p.poll() is None for p in group))
                    while k<32 and due+k*.125<=now()+.25:
                        for i,p in enumerate(ports):
                            tests[i].append(pool.submit(probe,p,due+k*.125,index*1000+up*100+i*40+k))
                        k+=1
                    peak=[max(n,r) for n,(_,r) in zip(peak,resources(group))]
                    wait_until(min(stop,now()+.05))
                require(k==32)
                phases.append(dict(bulk=[v.result(timeout=2) for v in bulk],
                    probes=[[[round(d,3),round(t,3) if n else t,n] for d,t,n in
                             (v.result(timeout=2) for v in line)] for line in tests]))
            heart=[v.result(timeout=3) for v in beats]
            current=resources(group)
            require(initial==link.peer)
            emit(dict(index=index,elapsed=now()-start,phases=phases,heart=heart,
                      replied=len(target.replied),peak=peak,rss=[r for _,r in current],
                      cpu=[round(b[0]-a[0],3) for a,b in zip(last,current)],
                      drops=[a-b for a,b in zip(link.drops,drops)],
                      losses=[a-b for a,b in zip(link.injected,losses)],
                      lag99=round(pct(link.lag,99)*1000,3)))
            last=current
        wait_until(start+COUNT*PERIOD)
        final=[sentinel(s,99999) for s in streams]
        link.close()
        require(initial==link.peer and all(p.poll() is None for p in group))
        emit(dict(final=final,elapsed=now()-start,replied=len(target.replied)))


if __name__=="__main__":
    stock,mihomo,arm=sys.argv[1:]
    require(arm in ("stock","bbr"))
    run(Path(stock),None,Path(mihomo),arm,"weak",73,True,exercise)
