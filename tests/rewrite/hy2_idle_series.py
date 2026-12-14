"""Measure startup and recurring wire overhead with 180 seconds of app silence."""
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import socket
import socketserver
import sys
import tempfile
import threading
import time

from hy2_idle_echo import HOST, ObservedExit, Link, launch, now, profiles, sentinel, resources


def run(stock, candidate):
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        target = stack.enter_context(socketserver.ThreadingTCPServer((HOST,0),ObservedExit))
        target.finished = threading.Event()
        target.read_timeout = 240
        threading.Thread(target=target.serve_forever,daemon=True).start()
        stack.callback(target.shutdown)
        srv,clients,udp,tcp = profiles(root,target.server_address[1])
        srv["inbounds"] = srv["inbounds"][:1]
        srv["inbounds"][0]["streamSettings"]["finalmask"]["quicParams"]["keepAlivePeriod"] = 10
        link = Link(stack,udp,rtt=100,upstream_mbps=80)
        client = clients[0]
        client["outbounds"][0]["settings"]["port"] = link.front[0].getsockname()[1]
        procs = [stack.enter_context(launch(candidate,srv,root/"server.log")),
                 stack.enter_context(launch(stock,client,root/"client.log"))]
        for _ in range(100):
            try:
                s = stack.enter_context(socket.create_connection((HOST,tcp[0]),timeout=12))
                break
            except ConnectionRefusedError:
                time.sleep(.05)
        else:
            raise RuntimeError("client unavailable")
        s.sendall(b"S")
        first = sentinel(s,0)
        previous = link.peer[0]
        samples = [resources(procs)]
        link.packet_log = []
        start = now()
        for i in range(1,7):
            time.sleep(max(0,start+30*i-now()))
            samples.append(resources(procs))
        idle = now()-start
        events = link.packet_log
        link.packet_log = None
        second = sentinel(s,1)
        if any(p.poll() is not None for p in procs) or previous is None or previous != link.peer[0]:
            raise RuntimeError("session lost")
        link.close()
        print(json.dumps(dict(first=first,second=second,idle=idle,samples=samples,
                              hashes=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (stock,candidate)],
                              packets=[[round(t-start,5),d,n] for t,d,n in events])),flush=True)


if __name__=="__main__":
    run(*map(Path,sys.argv[1:]))
