"""Continuously exercise one scoped HY2 listener in an offline Linux container."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import re
import socket
import socketserver
import tempfile
import threading
import time

from hy2_fair import (
    Exit,
    HOST,
    Link,
    PAYLOAD,
    download,
    launch,
    now,
    ping,
    profiles,
    read_echo,
    resources,
)
from check_hy2_fair import pct

PERIOD = 30
WINDOWS = 60


def wait_until(t):
    time.sleep(max(0, t - now()))


def upload(port, start):
    wait_until(start)
    with socket.create_connection((HOST, port), timeout=15) as s:
        s.sendall(b"U")
        for block in PAYLOAD:
            s.sendall(block)
        with s.makefile("rb") as reader:
            if reader.read(2) != b"OK":
                raise RuntimeError("upload failed")
    return now() - start


def sentinel(s, seq):
    start = now()
    token = seq.to_bytes(16, "big")
    s.sendall(token)
    return round(read_echo(s, token, start)[0], 3)


def continuous(s, index, origin):
    results = []
    for n in range(60):
        due = origin + n * 0.5
        wait_until(due)
        results.append([round((now() - due) * 1000, 3), sentinel(s, index * 60 + n + 1)])
    return results


def echo(port, seq, due):
    wait_until(due)
    delay = round((now() - due) * 1000, 3)
    try:
        ms, size = ping(port, seq.to_bytes(16, "big"))
        return [delay, round(ms, 3), size]
    except (OSError, EOFError) as exc:
        return [delay, type(exc).__name__, 0]


def run(stock, server, mode, count):
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        target = stack.enter_context(socketserver.ThreadingTCPServer((HOST, 0), Exit))
        target.wait = False
        target.lock = threading.Lock()
        target.replied = set()
        threading.Thread(target=target.serve_forever, daemon=True).start()
        stack.callback(target.shutdown)
        srv, clients, udp, tcp = profiles(root, target.server_address[1])
        srv["inbounds"] = srv["inbounds"][:1]
        link = Link(stack, udp)
        client = clients[0]
        client["outbounds"][0]["settings"]["port"] = link.front[0].getsockname()[1]
        selector = f"bounded-port:{udp[0]}" if mode == "bounded" else ""
        log = root / "server.log"
        group = [
            stack.enter_context(launch(server, srv, log, selector)),
            stack.enter_context(launch(stock, client, root / "client.log")),
        ]
        port = tcp[0]
        for _ in range(100):
            try:
                stream = stack.enter_context(socket.create_connection((HOST, port), timeout=12))
                break
            except ConnectionRefusedError:
                time.sleep(0.05)
        else:
            raise RuntimeError("unavailable local client")
        stream.sendall(b"S")
        cold = sentinel(stream, 0)
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=32))
        started = now()
        print(
            json.dumps(
                dict(
                    mode=mode,
                    windows=count,
                    cold=cold,
                    hashes=[hashlib.sha256(f.read_bytes()).hexdigest() for f in (stock, server)],
                )
            ),
            flush=True,
        )
        for index in range(count):
            origin = started + PERIOD * index
            wait_until(origin)
            link.origin = origin
            link.lag = []
            before = resources(group)
            drops = link.drops.copy()
            down = pool.submit(download, port, origin)
            up = pool.submit(upload, port, origin + 10)
            heart = pool.submit(continuous, stream, index, origin)
            checks = []
            peak = [0, 0]
            schedule = [i * 0.125 for i in range(40)] + [10 + i * 0.25 for i in range(20)]
            while now() < origin + PERIOD - 0.1:
                if link.task.done():
                    link.task.result()
                if any(p.poll() is not None for p in group):
                    raise RuntimeError("process stopped")
                while len(checks) < 60 and origin + schedule[len(checks)] <= now() + 0.25:
                    n = len(checks)
                    checks.append(pool.submit(echo, port, 10000 + index * 60 + n, origin + schedule[n]))
                peak = [max(old, rss) for old, (_, rss) in zip(peak, resources(group))]
                time.sleep(0.05)
            marks = down.result(timeout=1)
            seconds = up.result(timeout=1)
            heartbeats = heart.result(timeout=1)
            probes = [r.result(timeout=1) for r in checks]
            after = resources(group)
            if len(checks) != 60 or now() > origin + PERIOD + 0.5:
                raise RuntimeError("window overrun")
            print(
                json.dumps(
                    dict(
                        index=index,
                        elapsed=now() - started,
                        marks=marks,
                        up=seconds,
                        heartbeats=heartbeats,
                        probes=probes,
                        peak=peak,
                        rss=[r for _, r in after],
                        cpu=[round(c - a, 3) for (a, _), (c, _) in zip(before, after)],
                        drops=[a - b for a, b in zip(link.drops, drops)],
                        lag99=round(1000 * pct(link.lag, 99), 3),
                        replied=len(target.replied),
                    )
                ),
                flush=True,
            )
        wait_until(started + count * PERIOD)
        final = sentinel(stream, count * 60 + 1)
        link.close()
        if re.findall(r"XCLI HY2 sender=(\w+) port=(\d+)", log.read_text()) != [(mode, str(udp[0]))]:
            raise RuntimeError("listener mode mismatch")
        print(
            json.dumps(
                dict(elapsed=now() - started, final=final, mode=mode, replied=len(target.replied))
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("server", type=Path)
    parser.add_argument("mode", choices=["stock", "bounded"])
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    run(args.stock.resolve(), args.server.resolve(), args.mode, 1 if args.smoke else WINDOWS)
