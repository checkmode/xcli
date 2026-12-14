"""Two independent HY2 clients, one simulated FIFO. All sockets use loopback."""

import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import random
import select
import socket
import socketserver
import statistics
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "rewrite/core"))
from check_hy2_scope import HOST, launch, profiles

now = time.monotonic
COUNT = 192
PAYLOAD = [i.to_bytes(4, "big") + bytes(65532) for i in range(COUNT)]


class Exit(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(getattr(self.server, "read_timeout", 30))
        with self.request.makefile("rb") as r:
            ver, count = r.read(2)
            if ver != 5 or 0 not in r.read(count):
                return
            self.request.sendall(b"\x05\x00")
            if r.read(10) != bytes([5, 1, 0, 1, 192, 0, 2, 1, 1, 187]):
                return
            self.request.sendall(bytes([5, 0, 0, 1, 127, 0, 0, 1, 0, 0]))
            op = r.read(1)
            if op == b"D":
                for block in getattr(self.server, "payload", PAYLOAD):
                    self.request.sendall(block)
            elif op == b"U":
                trace = getattr(self.server, "upload_trace", None)
                if trace is not None:
                    trace.append(now())
                for block in PAYLOAD:
                    if r.read(len(block)) != block:
                        raise RuntimeError("upload mismatch")
                    if trace is not None:
                        trace.append(now())
                self.request.sendall(b"OK")
            elif op == b"S":
                while token := r.read(16):
                    self.request.sendall(token)
            elif op == b"E":
                token = r.read(16)
                if len(token) != 16:
                    return
                self.request.sendall(token)
                with self.server.lock:
                    self.server.replied.add(token)
                if self.server.wait:
                    r.read(1)


class Link:
    """One FIFO per direction, 20 ms each way by default, tail drop above 105 ms of queued service."""

    def __init__(self, stack, ports, scheduler=None, restore=4, *, rtt=40, loss=0, seed=0, wire=False,
                 upstream_ms=105, upstream_mbps=40):
        if upstream_mbps not in (20,40,80):
            raise ValueError("unsupported upstream rate")
        self.upstream_mbps = upstream_mbps
        if upstream_ms not in (25, 50, 105):
            raise ValueError("unsupported upstream queue")
        self.limits = (upstream_ms/1000, 0.105)
        self.delays = tuple(t / 2000 for t in rtt) if isinstance(rtt, tuple) else None
        if self.delays is not None and (len(self.delays) != 2 or min(self.delays) <= 0 or scheduler):
            raise ValueError("expected two positive FIFO path delays")
        self.one_way = rtt / 2000 if self.delays is None else None
        self.loss = loss
        self.random = [random.Random(2 * seed + d) for d in range(2)]
        self.injected = [0, 0]
        self.admitted = [0, 0]
        self.restore = restore
        self.bins = {}
        self.wire = {} if wire else None
        if wire and scheduler is not None:
            raise ValueError("wire accounting requires FIFO")
        self.capacity = restore if callable(restore) else None
        self.scheduler = scheduler
        self.routes = {}
        self.origin = None
        self.drops = [0, 0]
        self.down = [0, 0]
        self.lost = [0, 0]
        self.lag = []
        self.stop = threading.Event()
        self.queues = [deque() for _ in range(4 if self.delays else 2)]
        self.packet_log = None
        self.tails = [0.0, 0.0]
        self.peer = [None, None]
        self.front = []
        self.back = []
        for i in range(2):
            for direction, side in enumerate((self.front, self.back)):
                s = stack.enter_context(socket.socket(type=socket.SOCK_DGRAM))
                s.bind((HOST, 0))
                s.setblocking(False)
                side.append(s)
                self.routes[s] = (i, direction)
        self.ports = ports
        self.pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))
        self.task = self.pool.submit(self.run)
        stack.callback(self.close)

    def close(self):
        self.stop.set()
        self.task.result(timeout=3)

    def account(self, t, field, data):
        # Downlink UDP payload, including QUIC overhead and retries.
        k = -1 if self.origin is None or t < self.origin else int((t-self.origin)*20)
        if k not in self.wire:
            self.wire[k] = [0]*8
        self.wire[k][field] += len(data)
        self.wire[k][field+4] += 1

    def run(self):
        while not self.stop.is_set():
            t = now()
            wait = 0.01
            if self.scheduler:
                self.scheduler.advance(t, self.queues[1])
            for q in self.queues:
                while q and q[0][0] <= t:
                    at, sock, peer, data = q.popleft()
                    self.lag.append(t - at)
                    sock.sendto(data, peer)
                    if self.wire is not None and sock in self.front:
                        self.account(now(), 3, data)
                if q:
                    wait = min(wait, q[0][0] - t)
            for s in select.select(list(self.routes), [], [], max(0, wait))[0]:
                i, direction = self.routes[s]
                data, peer = s.recvfrom(65535)
                t = now()
                if direction == 0:
                    if self.peer[i] not in (None, peer):
                        raise RuntimeError("client transport replaced")
                    self.peer[i] = peer
                    dest = self.back[i], (HOST, self.ports[i])
                else:
                    if peer != (HOST, self.ports[i]):
                        raise RuntimeError("unexpected server")
                    dest = self.front[i], self.peer[i]
                    self.down[i] += 1
                    if self.wire is not None:
                        self.account(t, 0, data)
                if self.packet_log is not None:
                    self.packet_log.append((t,direction,len(data)+28))
                elapsed = t - self.origin if self.origin else 0
                mbps = 40 if direction else self.upstream_mbps
                if direction:
                    if self.capacity:
                        mbps = self.capacity(elapsed)
                    elif 1 <= elapsed < self.restore:
                        mbps = 16
                cost = (len(data) + 28) * 8 / (mbps * 1e6)
                if direction and self.scheduler:
                    for victim in self.scheduler.offer(t, i, cost, (*dest, data), self.queues[1]):
                        self.drops[1] += 1
                        self.lost[victim] += 1
                    continue
                end = max(t, self.tails[direction]) + cost
                if direction and self.capacity and self.origin is not None:
                    # Only for scheduled links. Store offered bytes, peak admitted
                    # service time and discards in nonempty ten millisecond bins.
                    k = int(elapsed * 100)
                    if k not in self.bins:
                        self.bins[k] = [0, 0, 0]
                    bucket = self.bins[k]
                    bucket[0] += len(data) + 28
                    if end - t > 0.105:
                        bucket[2] += 1
                    else:
                        bucket[1] = max(bucket[1], round((end - t) * 1e6))
                if end - t > self.limits[direction]:
                    self.drops[direction] += 1
                    self.lost[i] += direction
                    if direction and self.wire is not None:
                        self.account(t, 1, data)
                    continue
                self.tails[direction] = end
                if self.loss and self.origin is not None:
                    self.admitted[direction] += 1
                    if self.random[direction].random() < self.loss:
                        self.injected[direction] += 1
                        if direction and self.wire is not None:
                            self.account(t, 2, data)
                        continue
                # Both flows pay service against the same tail. Propagation
                # after serialization cannot hold a shorter path behind a longer one.
                if self.delays:
                    self.queues[2*i + direction].append((end + self.delays[i], *dest, data))
                else:
                    self.queues[direction].append((end + self.one_way, *dest, data))


def read_echo(s, token, start):
    # A timeout socket may return a partial MSG_WAITALL read. Only b"" is EOF.
    received = s.recv(len(token))
    first = (now() - start) * 1000
    initial = len(received)
    while len(received) < len(token):
        if not received:
            raise EOFError("empty echo")
        chunk = s.recv(len(token) - len(received))
        if not chunk:
            raise EOFError("incomplete echo")
        received += chunk
    if received != token:
        raise RuntimeError("corrupt echo")
    return first, initial


def ping(port, token):
    start = now()
    with socket.create_connection((HOST, port), timeout=5) as s:
        s.sendall(b"E" + token)
        return read_echo(s, token, start)


def download(port, start, payload=PAYLOAD):
    marks = []
    with socket.create_connection((HOST, port), timeout=30) as s, s.makefile("rb") as reader:
        s.sendall(b"D")
        for block in payload:
            if reader.read(len(block)) != block:
                raise RuntimeError("short or corrupt payload")
            marks.append(round(now() - start, 6))
    return marks


def probes(port, start, i, count=40):
    def once(n):
        due = start + 0.125 * n
        time.sleep(max(0, due - now()))
        delay = now() - due
        try:
            first, size = ping(port, bytes([i, n]) + bytes(14))
            result = round(first, 3)
        except (OSError, EOFError) as exc:
            result, size = type(exc).__name__, 0
        return [round(delay * 1000, 3), result, size]

    with ThreadPoolExecutor(max_workers=40) as pool:
        return list(pool.map(once, range(count)))


def resources(processes):
    stats = []
    for proc in processes:
        fields = Path(f"/proc/{proc.pid}/stat").read_text().rsplit(")", 1)[1].split()
        stats.append(
            (
                (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK"),
                int(fields[21]) * os.sysconf("SC_PAGE_SIZE"),
            )
        )
    return stats


def combine_listener(srv, ports, mode):
    if mode not in ("both", "off"):
        raise ValueError("one listener cannot select different sender policies")
    first, second = srv["inbounds"]
    first["settings"]["clients"].extend(second["settings"]["clients"])
    srv["inbounds"] = [first]
    return [ports[0], ports[0]]


def trial(stock, candidate, mode, wait, *, single=False, active_only=False, bulk=None, scheduler=None, restore=4, trace=None,
          payload=PAYLOAD, probe_count=40, rtt=40, loss=0, seed=0, wire=False):
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        target = stack.enter_context(socketserver.ThreadingTCPServer((HOST, 0), Exit))
        target.wait = wait
        target.payload = payload
        target.lock = threading.Lock()
        target.replied = set()
        threading.Thread(target=target.serve_forever, daemon=True).start()
        stack.callback(target.shutdown)
        srv, clients, udp, tcp = profiles(root, target.server_address[1])
        if active_only:
            if not single or bulk != 0:
                raise ValueError("single client requires shared listener and first bulk user")
        if single:
            udp = combine_listener(srv, udp, mode)
        if active_only:
            clients, tcp = clients[:1], tcp[:1]
        link = Link(stack, udp, scheduler, restore, rtt=rtt, loss=loss, seed=seed, wire=wire)
        selected = [mode == "both" or mode == str(i) for i in range(2)]
        env = {
            "off": "",
            "both": "bounded",
            "0": f"bounded-port:{udp[0]}",
            "1": f"bounded-port:{udp[1]}",
        }[mode]
        log = root / "server.log"
        core = stack.enter_context(launch(candidate, srv, log, env))
        workers = []
        for i, c in enumerate(clients):
            c["outbounds"][0]["settings"]["port"] = link.front[i].getsockname()[1]
            workers.append(stack.enter_context(launch(stock, c, root / f"c{i}", "")))
        for port in tcp:
            for _ in range(100):
                try:
                    ping(port, bytes([255]) * 16)
                    break
                except ConnectionRefusedError:
                    time.sleep(0.02)
            else:
                raise RuntimeError("client unavailable")
        group = [core, *workers]
        before = resources(group)
        peak = 0
        with ThreadPoolExecutor(max_workers=4) as pool:
            link.origin = now()
            active = [0, 1] if bulk is None else [bulk]
            results = [pool.submit(download, tcp[i], link.origin, payload) for i in active]
            results += [pool.submit(probes, p, link.origin, i, probe_count) for i, p in enumerate(tcp)]
            while not all(r.done() for r in results):
                current = resources(group)
                peak = max(peak, sum(r for _, r in current))
                if link.task.done():
                    link.task.result()
                time.sleep(0.1)
            marks = [[], []]
            for i, future in zip(active, results):
                marks[i] = future.result()
            replies = [r.result() for r in results[len(active):]]
        cpu = [round(c - base, 3) for (c, _), (base, _) in zip(resources(group), before)]
        if any(p.poll() is not None for p in [core, *workers]):
            raise RuntimeError("process exited")
        markers = re.findall(r"XCLI HY2 sender=(\w+) port=(\d+)", log.read_text())
        if candidate == stock:
            if mode != "off" or markers:
                raise RuntimeError("unexpected stock selector")
        elif sorted(markers) != sorted(
            ("bounded" if flag else "stock", str(p)) for flag, p in zip(selected, udp[:1] if single else udp)
        ):
            raise RuntimeError("unexpected sender")
        if trace is not None:
            trace(log.read_text(), link.origin)
        link.close()
        missing = [
            [n for n in range(probe_count) if bytes([i, n]) + bytes(14) not in target.replied] for i in range(len(tcp))
        ]
        return dict(
            **({"wire": [[k, *v] for k, v in sorted(link.wire.items())],
                "pending": [len(data) for q in link.queues for _, sock, _, data in q
                            if sock in link.front]} if wire else {}),
            **({"admitted": link.admitted, "injected": link.injected} if loss else {}),
            **({"bins": [[k, *v] for k, v in link.bins.items()]} if link.capacity else {}),
            **({"listeners": len(srv["inbounds"])} if single else {}),
            mode=mode,
            wait=wait,
            missing=missing,
            cpu=cpu,
            peak=peak,
            down=link.down,
            lost=link.lost,
            marks=marks,
            probes=replies,
            drops=link.drops,
            lag99_ms=round(statistics.quantiles(link.lag, n=100)[98] * 1000, 3),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--wait", action="store_true", help="exit waits for echo client close")
    parser.add_argument("mode", nargs="+", choices=["off", "both", "0", "1"])
    order = parser.add_mutually_exclusive_group()
    order.add_argument("--compare", type=Path, help="alternate two server binaries in each mode")
    order.add_argument(
        "--paired", action="store_true", help="alternate exit close order within each mode"
    )
    args = parser.parse_args()
    stock = args.stock.resolve()
    servers = [args.candidate.resolve()]
    if args.compare:
        servers.append(args.compare.resolve())
    digests = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in [stock, *servers]}
    for index, mode in enumerate(args.mode):
        first = index % 2 == 1
        for binary in (servers[::-1] if first else servers):
            identity = dict(stock=digests[stock], candidate=digests[binary])
            for wait in ([first, not first] if args.paired else [args.wait]):
                row = trial(stock, binary, mode, wait)
                print(json.dumps(dict(identity=identity, **row)), flush=True)
