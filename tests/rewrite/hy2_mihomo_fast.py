"""Measure stock HY2 application goodput on an asymmetric simulated link."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

from hy2_mihomo_idle import run, resources, probe, connect, now, wait_until, sentinel, pct, require
from hy2_mihomo_soak import emit


def fetch(port,due,payload):
    wait_until(due)
    start=now()
    marks=[]
    with connect(port) as s,s.makefile("rb") as f:
        s.sendall(b"D")
        for index,block in enumerate(payload,1):
            require(f.read(len(block))==block)
            if index%16==0:
                marks.append(round(now()-start,6))
    return dict(delay=start-due,marks=marks)


def requests(pool,ports,origin,count):
    tests=[[],[]]
    for k in range(30):
        wait_until(origin+k*.1-.1)
        for i,p in enumerate(ports):
            tests[i].append(pool.submit(probe,p,origin+k*.1,count*1000+i*100+k))
    return [[v.result(timeout=15) for v in line] for line in tests]


def exercise(header,group,streams,ports,initial,link,target):
    target.payload=[i.to_bytes(4,"big")+bytes(65532) for i in range(1024)]
    link.capacity=lambda elapsed:200
    emit(dict(header,down=200,up=40,blocks=len(target.payload)))
    with ThreadPoolExecutor(max_workers=32) as pool:
        for count in (1,2):
            origin=now()+.25
            link.origin=origin
            link.lag=[]
            init=resources(group)
            peak=[0]*3
            lost=link.injected.copy()
            drops=link.drops.copy()
            bulk=[pool.submit(fetch,p,origin,target.payload) for p in ports[:count]]
            tests=pool.submit(requests,pool,ports,origin,count)
            beats=[]
            for j in range(50):
                due=origin+j*.25
                wait_until(due)
                if link.task.done():
                    link.task.result()
                work=[pool.submit(sentinel,s,count*1000+j) for s in streams]
                beats.append([v.result() for v in work])
                peak=[max(prev,r) for prev,(_,r) in zip(peak,resources(group))]
                if j>=14 and all(f.done() for f in bulk):
                    break
            transfers=[f.result(timeout=20) for f in bulk]
            probes=tests.result(timeout=20)
            after=resources(group)
            require(initial==link.peer and all(p.poll() is None for p in group))
            emit(dict(count=count,bulk=transfers,probes=probes,heart=beats,
                end=now()-origin,lag99=pct(link.lag,99)*1000,replies=len(target.replied),
                drops=[x-y for x,y in zip(link.drops,drops)],
                losses=[x-y for x,y in zip(link.injected,lost)],
                cpu=[round(b[0]-a[0],3) for a,b in zip(init,after)],peak=peak))
            wait_until(now()+1)
    final=[sentinel(s,99999) for s in streams]
    link.close()
    require(initial==link.peer and all(p.poll() is None for p in group))
    emit(dict(final=final,replied=len(target.replied)))


if __name__=="__main__":
    stock,mihomo,arm,seed,*options=sys.argv[1:]
    require(len(options)<=1)
    require(arm in ("stock","bbr"))
    run(Path(stock),None,Path(mihomo),arm,"weak",int(seed),True,exercise,bbr_profile=options[0] if options else None)
