"""Isolated two-user HY2 checks with real Mihomo clients and a synthetic SOCKS exit."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import socket
import socketserver
import subprocess
import tempfile
import threading
import time

from hy2_fair import HOST, Link, Exit, PAYLOAD, profiles, launch, resources, now, read_echo
from hy2_scoped_soak import sentinel, wait_until
from check_hy2_fair import require, pct


def connect(port):
    s = socket.create_connection((HOST,port),timeout=15)
    try:
        with s.makefile("rb") as r:
            s.sendall(bytes.fromhex("050100"))
            require(r.read(2)==bytes.fromhex("0500"))
            s.sendall(bytes.fromhex("05010001c000020101bb"))
            head = r.read(4)
            require(head[:3]==bytes.fromhex("050000"))
            n = {1:6,4:18}[head[3]]
            require(len(r.read(n))==n)
        return s
    except BaseException:
        s.close()
        raise


def start_peer(stack, root, binary, port, remote, user):
    home = root/str(port)
    home.mkdir()
    proxy = dict(name="lab",type="hysteria2",server=HOST,port=remote,sni="localhost",
                 password=user["auth"],udp=False)
    proxy["skip-cert-verify"] = False
    cfg = {"socks-port":port,"allow-lan":False,"mode":"rule","log-level":"error",
           "proxies":[proxy],"rules":["MATCH,lab"]}
    (home/"config.yaml").write_text(json.dumps(cfg))
    p = stack.enter_context(subprocess.Popen([binary,"-d",home],
        env=dict(os.environ,SSL_CERT_FILE=str(root/"cert.pem"),GOMAXPROCS="2"),
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL))
    stack.callback(p.terminate)
    for _ in range(150):
        require(p.poll() is None)
        try:
            with socket.create_connection((HOST,port),timeout=1):
                return p
        except ConnectionRefusedError:
            time.sleep(.02)
    raise RuntimeError("Mihomo startup")


def transfer(port, due, up):
    wait_until(due)
    start=now()
    with connect(port) as s, s.makefile("rb") as reader:
        if up:
            s.sendall(b"U")
            for block in PAYLOAD:
                s.sendall(block)
            require(reader.read(2)==b"OK")
        else:
            s.sendall(b"D")
            for block in PAYLOAD:
                require(reader.read(len(block))==block)
    return [start-due,now()-start]


def probe(port, due, seq):
    wait_until(due)
    start=now()
    token=seq.to_bytes(16,"big")
    try:
        with connect(port) as s:
            s.sendall(b"E"+token)
            ms,n=read_echo(s,token,start)
        return [(start-due)*1000,ms,n]
    except (EOFError,OSError) as exc:
        return [(start-due)*1000,type(exc).__name__,0]


def run(stock, candidate, mihomo, arm, mode, seed, sender_series=False, experiment=None, configure=None, bbr_profile=None, schedule=None):
    with ExitStack() as stack:
        root=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        target=stack.enter_context(socketserver.ThreadingTCPServer((HOST,0),Exit))
        target.read_timeout=120
        target.wait=False
        target.replied=set()
        target.lock=threading.Lock()
        threading.Thread(target=target.serve_forever,daemon=True).start()
        stack.callback(target.shutdown)
        srv,_,udp,tcp=profiles(root,target.server_address[1])
        users=[v["settings"]["clients"][0] for v in srv["inbounds"]]
        require(len({u["auth"] for u in users})==2)
        srv["inbounds"]=srv["inbounds"][:1]
        entry=srv["inbounds"][0]
        entry["settings"]["clients"]=users
        if arm in ("bbr","reno"):
            entry["streamSettings"]["finalmask"]["quicParams"]["congestion"] = arm
        if bbr_profile is not None:
            require(arm=="bbr" and bbr_profile in ("standard","conservative"))
            entry["streamSettings"]["finalmask"]["quicParams"]["bbrProfile"]=bbr_profile
        if arm=="active":
            entry["streamSettings"]["finalmask"]["quicParams"]["keepAlivePeriod"]=10
        link=Link(stack,[udp[0]]*2,rtt=100,restore=0,seed=seed,loss=.0025 if mode=="weak" else 0)
        binary=stock if arm in ("stock","bbr","reno") else candidate
        if configure is not None:
            configure(stack,root,binary,srv)
        group=[stack.enter_context(launch(binary,srv,root/"xray.log"))]
        for port,front,user in zip(tcp,link.front,users):
            group.append(start_peer(stack,root,mihomo,port,front.getsockname()[1],user))
        streams=[]
        cold=[]
        for i,port in enumerate(tcp):
            start=now()
            s=stack.enter_context(connect(port))
            streams.append(s)
            s.sendall(b"S")
            sentinel(s,i)
            cold.append((now()-start)*1000)
        initial=link.peer.copy()
        require(None not in initial and len(set(initial))==2)
        before=resources(group)
        result=dict(mode=mode,arm=arm,seed=seed,cold=cold,
                    version=subprocess.check_output([mihomo,"-v"],text=True).splitlines()[0],
                    hashes=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (binary,mihomo)])
        if sender_series:
            result["sender"] = entry["streamSettings"]["finalmask"]["quicParams"]["congestion"]
        if bbr_profile is not None:
            result["profile"]=entry["streamSettings"]["finalmask"]["quicParams"]["bbrProfile"]
        if experiment is not None:
            return experiment(result,group,streams,tcp,initial,link,target)
        if mode=="idle":
            link.packet_log=[]
            start=now()
            time.sleep(45)
            result["idle"]=now()-start
            events=link.packet_log
            link.packet_log=None
            result["packets"]=[[t-start,d,n] for t,d,n in events]
            values=[]
            for i,s in enumerate(streams):
                try:
                    values.append(sentinel(s,i+2))
                except (EOFError,OSError) as exc:
                    values.append(type(exc).__name__)
            result["echo"]=values
        else:
            pool=stack.enter_context(ThreadPoolExecutor(max_workers=48))
            result["phases"]=[]
            for j in range(2):
                start=now()+.15
                if schedule and j==0:
                    result["plan"]=schedule
                    result["start_us"]=time.time_ns()//1000+round((start-now())*1e6)
                    if schedule=="step":
                        link.capacity=lambda t:200 if t<.6 else 20 if t<3 else 40
                link.origin=start
                batches=[pool.submit(transfer,p,start,j) for p in tcp]
                tests=[[pool.submit(probe,p,start+k*.125,1000*j+100*i+k) for k in range(32)]
                       for i,p in enumerate(tcp)]
                beats=[]
                for k in range(10):
                    due=start+k*.5
                    wait_until(due)
                    work=[pool.submit(sentinel,s,1000*j+100*i+k+10) for i,s in enumerate(streams)]
                    beats.append([v.result() for v in work])
                result["phases"].append(dict(bulk=[v.result() for v in batches],
                    probes=[[v.result() for v in line] for line in tests],heart=beats))
                if schedule=="step" and j==0:
                    link.capacity=None
                    result["bins"]=sorted([k,*v] for k,v in link.bins.copy().items())
            result.update(replies=len(target.replied),injected=link.injected,drops=link.drops,
                          lag99=pct(link.lag,99)*1000)
        after=resources(group)
        link.close()
        require(initial==link.peer and all(p.poll() is None for p in group))
        result.update(cpu=[b[0]-a[0] for a,b in zip(before,after)],rss=[r for _,r in after])
        print(json.dumps(result),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("stock","candidate","mihomo"):
        p.add_argument(name,type=Path)
    p.add_argument("arm",choices=("active","stock","off","bbr","reno"))
    p.add_argument("mode",choices=("idle","clean","weak"))
    p.add_argument("seed",type=int)
    p.add_argument("--sender-series",action="store_true")
    args=p.parse_args()
    if args.sender_series and (args.mode=="idle" or args.arm not in ("stock","bbr","reno")):
        p.error("invalid sender series")
    if not args.sender_series and args.arm in ("bbr","reno"):
        p.error("expected sender series")
    run(**vars(args))
