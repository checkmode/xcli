"""Continuously exercise one scoped HY2 listener in an offline Linux container."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import hashlib
import json
import os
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
    sent = [now()]
    with socket.create_connection((HOST, port), timeout=15) as s:
        s.sendall(b"U")
        sent.append(now())
        for block in PAYLOAD:
            s.sendall(block)
            sent.append(now())
        with s.makefile("rb") as reader:
            if reader.read(2) != b"OK":
                raise RuntimeError("upload failed")
    return now() - start, sent


def watch_bbr(log, start, done):
    # The original client prints wall time with only second precision.
    # Timestamp observation of its phase changes on the same monotonic clock.
    events = []
    with log.open("rb") as reader:
        wait_until(start - 0.1)
        if b"[BBRSender]" not in reader.read():
            raise RuntimeError("no client BBR diagnostics")
        while True:
            finished = done.done()
            for line in reader.readlines():
                match = re.search(rb"\[BBRSender\].*Phase: (\w+)", line)
                if match:
                    events.append([round(now() - start, 6), match[1].decode("ascii")])
            if finished:
                return events
            time.sleep(0.005)


def credit_events(path, origin):
    result = []
    for line in path.read_bytes().splitlines():
        if line.startswith(b"LAB_CREDIT "):
            stamp, stream, read, old, new, offset, base, smooth = map(int,line.split()[1:])
            t = stamp/1e9-origin
            if t >= 0:
                result.append([round(t,6),stream,read,old,new,offset,base,smooth])
    return result


def rate_events(path, origin):
    events = []
    for line in path.read_bytes().splitlines():
        if line.startswith(b"LAB_RATE "):
            stamp, elapsed, base, smooth, old, delivered, rate = map(int, line.split()[1:])
            t = stamp / 1e9 - origin
            if t >= 0:
                events.append([round(t, 6), elapsed, base, smooth, old, delivered, rate])
    return events


def minimum_events(path, origin, first):
    events = []
    for line in path.read_bytes().splitlines():
        if line.startswith(b"LAB_MIN "):
            _, stamp, event, age, previous, sample, expired, quiet = line.split()
            if expired not in (b"true", b"false") or quiet not in (b"true", b"false"):
                raise ValueError("invalid minimum RTT flags")
            t = int(stamp) / 1e9 - origin
            if t >= 0 or first:
                events.append([round(t, 6), event.decode("ascii"), int(age), int(previous),
                               int(sample), int(expired == b"true"), int(quiet == b"true")])
    return events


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


def echo(port, seq, due, sample=None):
    wait_until(due)
    if sample is not None:
        link, rows, i = sample
        rows[i] = queue_snapshot(link)
    delay = round((now() - due) * 1000, 3)
    try:
        ms, size = ping(port, seq.to_bytes(16, "big"))
        return [delay, round(ms, 3), size]
    except (OSError, EOFError) as exc:
        return [delay, type(exc).__name__, 0]


def set_stream_window(server, kib, maximum=None):
    if kib not in (384, 640, 768, 8192) or len(server["inbounds"]) != 1:
        raise ValueError("expected one lab listener and a supported stream window")
    params = server["inbounds"][0]["streamSettings"]["finalmask"]["quicParams"]
    cap = kib if maximum is None else maximum
    if cap < kib or (maximum is not None and cap not in (1024,8192)):
        raise ValueError("invalid stream receive limit")
    params.update(initStreamReceiveWindow=kib*1024, maxStreamReceiveWindow=cap*1024)


def queue_snapshot(link):
    # A dispatch-time observation of queued service, not a per-packet delay.
    up, down = link.tails
    stamp = now()
    return [round(max(0, t-stamp)*1000, 3) for t in (up,down)]


def run(stock, server, mode, count, offset=10, *, rtt=40, upstream_ms=None, stream_kib=None, max_kib=None, upstream_mbps=40, next_rate=None):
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
        if stream_kib is not None:
            set_stream_window(srv, stream_kib, max_kib)
        link = Link(stack, udp, rtt=rtt, upstream_ms=105 if upstream_ms is None else upstream_ms, upstream_mbps=upstream_mbps)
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
        print(
            json.dumps(
                dict(
                    mode=mode,
                    **({"credit_mode":os.environ["XCLI_LAB_CREDIT"]} if os.getenv("XCLI_LAB_CREDIT") else {}),
                    **({"next_rate":next_rate} if next_rate else {}),
                    windows=count,
                    upload_offset=offset,
                    rtt_ms=rtt, upstream_mbps=upstream_mbps,
                    **({"max_kib": max_kib} if max_kib is not None else {}),
                    **({"stream_kib": stream_kib} if stream_kib is not None else {}),
                    **({"upstream_ms": upstream_ms} if upstream_ms is not None else {}),
                    cold=cold,
                    hashes=[hashlib.sha256(f.read_bytes()).hexdigest() for f in (stock, server)],
                )
            ),
            flush=True,
        )
        started = now()
        for index in range(count):
            origin = started + PERIOD * index
            wait_until(origin)
            if index == 1 and next_rate:
                link.upstream_mbps = next_rate
            link.origin = origin
            link.lag = []
            before = resources(group)
            drops = link.drops.copy()
            down = pool.submit(download, port, origin)
            target.upload_trace = []
            up = pool.submit(upload, port, origin + offset)
            monitor = None
            if os.getenv("HYSTERIA_BBR_DEBUG") == "1":
                monitor = pool.submit(watch_bbr, root / "client.log", origin + offset, up)
            heart = pool.submit(continuous, stream, index, origin)
            checks = []
            snapshots = [None]*60
            peak = [0, 0]
            schedule = [i * 0.125 for i in range(40)] + [offset + i * 0.25 for i in range(20)]
            while now() < origin + PERIOD - 0.1:
                if link.task.done():
                    link.task.result()
                if any(p.poll() is not None for p in group):
                    raise RuntimeError("process stopped")
                while len(checks) < 60 and origin + schedule[len(checks)] <= now() + 0.25:
                    n = len(checks)
                    sample = (link, snapshots, n) if upstream_ms is not None else None
                    checks.append(pool.submit(echo, port, 10000 + index * 60 + n, origin + schedule[n], sample))
                peak = [max(old, rss) for old, (_, rss) in zip(peak, resources(group))]
                time.sleep(0.05)
            marks = down.result(timeout=1)
            seconds, sent = up.result(timeout=1)
            if len(target.upload_trace) != len(PAYLOAD) + 1:
                raise RuntimeError("missing upload marks")
            def relative(marks):
                return [round(t - (origin + offset), 6) for t in marks]

            heartbeats = heart.result(timeout=1)
            probes = [r.result(timeout=1) for r in checks]
            after = resources(group)
            if len(checks) != 60 or now() > origin + PERIOD + 0.5:
                raise RuntimeError("window overrun")
            print(
                json.dumps(
                    dict(
                        **({"link_rate":link.upstream_mbps, "hints":[
                            list(map(int,line.split()[1:])) for line in log.read_bytes().splitlines()
                            if line.startswith(b"LAB_HINT ")]} if next_rate else {}),
                        index=index,
                        elapsed=now() - started,
                        marks=marks,
                        up=seconds,
                        rates=rate_events(log, origin),
                        **({"credit":credit_events(log, origin)}
                           if os.getenv("XCLI_LAB_CREDIT") else {}),
                        minimum=minimum_events(root / "client.log", origin, index == 0),
                        bbr=monitor.result(timeout=1) if monitor else None,
                        sent=relative(sent),
                        received=relative(target.upload_trace),
                        heartbeats=heartbeats,
                        probes=probes,
                        **({"queues": snapshots} if upstream_ms is not None else {}),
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
    parser.add_argument("--trace-windows", type=int, choices=range(2, WINDOWS))
    parser.add_argument("--upload-offset", type=int, choices=range(7, 16), default=10)
    parser.add_argument("--rtt", type=int, default=40, choices=(40, 100, 160))
    parser.add_argument("--upstream-ms", type=int, choices=(25, 50, 105))
    parser.add_argument("--stream-kib", type=int, choices=(384, 640, 768, 8192))
    parser.add_argument("--max-kib", type=int, choices=(1024,8192))
    parser.add_argument("--upstream-mbps",type=int,choices=(20,40,80),default=40)
    parser.add_argument("--next-rate",type=int,choices=(20,40,80))
    args = parser.parse_args()
    if args.next_rate and args.trace_windows != 2:
        parser.error("two cycles required for transition")
    if args.max_kib is not None and args.stream_kib is None:
        parser.error("--max-kib requires --stream-kib")
    if args.smoke and args.trace_windows:
        parser.error("select one duration")
    count = 1 if args.smoke else (args.trace_windows or WINDOWS)
    run(args.stock.resolve(), args.server.resolve(), args.mode, count, args.upload_offset, rtt=args.rtt, upstream_ms=args.upstream_ms, stream_kib=args.stream_kib, max_kib=args.max_kib, upstream_mbps=args.upstream_mbps, next_rate=args.next_rate)
