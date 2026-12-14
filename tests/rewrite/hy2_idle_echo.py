"""Isolate persistence of one idle HY2 stream without opening another stream."""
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

from hy2_scoped_soak import HOST, Exit, Link, launch, now, profiles, sentinel, resources


def check_echo(result):
    if not (result["idle"] >= 40 and result["first"] > 0 and result["same_peer"]):
        raise ValueError("incomplete idle trial")
    if result["second"] is None:
        if result["failure"] not in ("EOFError","ConnectionResetError","BrokenPipeError","TimeoutError"):
            raise ValueError("unclassified failure")
    elif result["second"] <= 0 or result["failure"] is not None:
        raise ValueError("invalid echo")


class ObservedExit(Exit):
    def finish(self):
        self.server.finished_at = now()
        self.server.finished.set()


def run(stock, keepalive, *, candidate=None, arm=None):
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        target = stack.enter_context(socketserver.ThreadingTCPServer((HOST, 0), ObservedExit))
        target.finished = threading.Event()
        target.read_timeout = 90
        threading.Thread(target=target.serve_forever, daemon=True).start()
        stack.callback(target.shutdown)
        srv, clients, udp, tcp = profiles(root, target.server_address[1])
        srv["inbounds"] = srv["inbounds"][:1]
        link = Link(stack, udp, rtt=100, upstream_mbps=80)
        if arm in ("stock", "active", "abort"):
            srv["inbounds"][0]["streamSettings"]["finalmask"]["quicParams"]["keepAlivePeriod"] = 10
        binary = candidate if arm in ("off","active","abort") else stock
        client = clients[0]
        if keepalive:
            client["outbounds"][0]["streamSettings"]["finalmask"]["quicParams"]["keepAlivePeriod"] = 10
        client["outbounds"][0]["settings"]["port"] = link.front[0].getsockname()[1]
        server = stack.enter_context(launch(binary, srv, root/"server.log"))
        peer = stack.enter_context(launch(stock, client, root/"client.log"))
        for _ in range(100):
            try:
                s = stack.enter_context(socket.create_connection((HOST,tcp[0]), timeout=12))
                break
            except ConnectionRefusedError:
                time.sleep(.05)
        else:
            raise RuntimeError("client unavailable")
        s.sendall(b"S")
        first = sentinel(s,0)
        previous = link.peer[0]
        before = resources([server,peer])
        link.packet_log = []
        start = now()
        time.sleep(40)
        idle = now()-start
        after = resources([server,peer])
        events = link.packet_log
        link.packet_log = []
        failure = second = None
        try:
            second = sentinel(s,1)
        except (EOFError,ConnectionResetError,BrokenPipeError,TimeoutError) as exc:
            failure = type(exc).__name__
        if server.poll() is not None or peer.poll() is not None:
            raise RuntimeError("process stopped")
        details = {}
        if arm:
            stop = now()
            link.packet_log = []
            if arm == "abort":
                peer.kill()
                peer.wait(timeout=3)
            else:
                s.close()
            if not target.finished.wait(48):
                raise RuntimeError("exit stream not released")
            closed = target.finished_at - stop
            time.sleep(23 if arm == "active" else 1)
            if server.poll() is not None:
                raise RuntimeError("server stopped")
            details = dict(arm=arm, server_sha=hashlib.sha256(binary.read_bytes()).hexdigest(),
                           packets=[[round(t-start,5),d,n] for t,d,n in events],
                           after_close=[[round(t-stop,5),d,n] for t,d,n in link.packet_log],
                           observe=now()-stop, closed=closed,
                           cpu=[round(b[0]-a[0],3) for a,b in zip(before,after)],
                           rss=[b[1] for b in after])
        link.close()
        result = dict(**details, idle=idle, first=first, second=second, failure=failure,
                      same_peer=previous is not None and previous == link.peer[0],
                      keepalive=keepalive, sha256=hashlib.sha256(stock.read_bytes()).hexdigest())
        check_echo(result)
        print(json.dumps(result),flush=True)


if __name__ == "__main__":
    if len(sys.argv)==4 and sys.argv[3] in ("stock","active","off","abort"):
        run(Path(sys.argv[1]),False,candidate=Path(sys.argv[2]),arm=sys.argv[3])
        sys.exit(0)
    if sys.argv[2:] not in ([],["--keepalive"]):
        raise ValueError("unexpected option")
    run(Path(sys.argv[1]),len(sys.argv)==3)
