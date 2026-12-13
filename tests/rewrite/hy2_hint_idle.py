"""Check whether a live QUIC connection stops reusing stream estimates after idle."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import socket
import socketserver
import sys
import tempfile
import threading
import time

from check_hy2_fair import require
from hy2_scoped_soak import (HOST, Exit, Link, credit_events, launch, now, profiles,
                             sentinel, set_stream_window, upload)


def check_idle(rows, *, native=False):
    require(len(rows) == 4)
    ids = []
    for i, row in enumerate(rows):
        require(row["idle"] >= (0, 2, 40, 2)[i])
        require(0 < row["elapsed"] < 15 and 0 < row["echo_ms"] < 12000)
        if native:
            require(not row["hints"])
            continue
        require(row["window"] > 384*1024 and row["grant"] >= 12<<20)
        ids.append(row["stream"])
        if i in (0, 2):
            require(row["hints"] == [])
        else:
            require(len(row["hints"]) == 1)
            stream, age, cached, fresh, cap = row["hints"][0]
            require(stream == ids[-1] and 2e9 <= age <= 35e9)
            require(cached > 384*1024 and cap == min(cached, fresh, 2<<20))
    require(ids == sorted(set(ids)))


def run(stock, server, *, keepalive=False, native=False):
    require(os.getenv("XCLI_LAB_CREDIT") == "hint")
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        target = stack.enter_context(socketserver.ThreadingTCPServer((HOST, 0), Exit))
        target.read_timeout = 90
        threading.Thread(target=target.serve_forever, daemon=True).start()
        stack.callback(target.shutdown)
        srv, clients, udp, tcp = profiles(root, target.server_address[1])
        srv["inbounds"] = srv["inbounds"][:1]
        if not native:
            set_stream_window(srv, 384, 8192)
        link = Link(stack, udp, rtt=100, upstream_mbps=80)
        client = clients[0]
        if keepalive:
            client["outbounds"][0]["streamSettings"]["finalmask"]["quicParams"]["keepAlivePeriod"] = 10
        client["outbounds"][0]["settings"]["port"] = link.front[0].getsockname()[1]
        log = root/"server.log"
        stack.enter_context(launch(server, srv, log, "" if native else f"bounded-port:{udp[0]}"))
        stack.enter_context(launch(stock, client, root/"client.log"))
        for _ in range(100):
            try:
                s = stack.enter_context(socket.create_connection((HOST,tcp[0]), timeout=12))
                break
            except ConnectionRefusedError:
                time.sleep(.05)
        else:
            raise RuntimeError("client unavailable")
        s.sendall(b"S")
        sentinel(s,0)
        rows = []
        previous = now()
        for i, pause in enumerate((0,2,40,2)):
            time.sleep(pause)
            started = now()
            elapsed,_ = upload(tcp[0],started)
            echo_ms = sentinel(s,i+1)
            previous, idle = now(), started-previous
            events = credit_events(log,started)
            if native:
                require(not events)
                rows.append(dict(idle=idle, elapsed=elapsed, echo_ms=echo_ms, hints=[]))
                continue
            require(len({event[1] for event in events}) == 1)
            _, stream, _, _, window, grant, _, _ = events[-1]
            hints = [list(map(int,line.split()[1:])) for line in log.read_bytes().splitlines()
                     if line.startswith(b"LAB_HINT ") and int(line.split()[1]) == stream]
            rows.append(dict(idle=idle,elapsed=elapsed,echo_ms=echo_ms,stream=stream,
                             window=window,grant=grant,hints=hints))
        link.close()
        if not native:
            require("XCLI HY2 sender=bounded " in log.read_text())
        print(json.dumps(dict(rows=rows,native=native,keepalive=keepalive,hashes=[hashlib.sha256(p.read_bytes()).hexdigest()
                                               for p in (stock,server)])),flush=True)
        check_idle(rows,native=native)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("server", type=Path)
    parser.add_argument("--keepalive", action="store_true")
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    require(not args.native or args.stock == args.server)
    run(**vars(args))
