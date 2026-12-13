"""Isolate upload, download and shared bursts on a synthetic TLS listener."""
import argparse
import asyncio
import json
from pathlib import Path
import socket
import subprocess
import tempfile
from time import monotonic as now

from bench_ws_soak import Soak, counters, emit, until, usage
from check_ws_nginx import replay, trial


def sequence(rep):
    modes = ["idle", "D", "DU", "U"]
    return [modes[(i + j + rep) % 4] for i in range(4) for j in (0, 1, 3, 2)]


async def queue_sample(due):
    await until(due + .45)
    start = now()
    result = json.loads(subprocess.check_output(["tc", "-s", "-j", "qdisc", "show", "dev", "lo"]))
    q, = [x for x in result if x["kind"] == "netem" and x["handle"] == "20:"]
    return [round((start - due) * 1000, 3), round((now() - due) * 1000, 3), q["backlog"], q["drops"]]


class Direction(Soak):
    def __init__(self, rep):
        self.modes = sequence(rep)
        super().__init__(5 * len(self.modes))
        self.count = 1 + sum(10 + len(mode.replace("idle", "")) for mode in self.modes)

    period = 5
    sample_queue = staticmethod(queue_sample)

    async def schedule(self, start, reader, writer):
        async def window(n, mode):
            due = start + self.period * n
            await until(due)
            kinds = mode.replace("idle", "")
            jobs = [self.exchange(due, n, k.encode()) for k in kinds]
            jobs.extend(self.exchange(due + i / 2, n * 10 + i, b"E") for i in range(10))
            queue, *out = await asyncio.gather(self.sample_queue(due), *jobs)
            emit(n=n, mode=mode, bulk=out[:len(kinds)], short=out[len(kinds):], queue=queue)

        async with asyncio.TaskGroup() as tasks:
            for n, mode in enumerate(self.modes):
                tasks.create_task(window(n, mode))
            for i in range(self.seconds):
                await until(start + i)
                data = i.to_bytes(8, "big")
                writer.write(data)
                if await asyncio.wait_for(reader.readexactly(8), 6) != data:
                    raise ValueError("heartbeat")
                emit(beat=i, ms=round(1000 * (now() - start - i), 3), sample=usage())
            await until(start + self.seconds)
            writer.write(b"last")
            if await asyncio.wait_for(reader.readexactly(4), 6) != b"last":
                raise ValueError("final echo")
        return usage(), round(now() - start, 4)


def calibration(wide):
    requested = (640, 768) if wide else (384, 384)
    with socket.socket() as sock:
        options = (socket.SO_SNDBUF, socket.SO_RCVBUF)
        for k, kib in zip(options, requested):
            sock.setsockopt(socket.SOL_SOCKET, k, kib * 1024)
        return [sock.getsockopt(socket.SOL_SOCKET, k) for k in options]


async def pair(lab, rep, wide, split):
    if split:
        order = (False, "send", "receive")
        order = order[rep:] + order[:rep]
    else:
        order = (True, False) if rep == 1 else (False, True)
    for bounded in order:
        async def run(lab, root):
            batch = Direction(rep)
            before = counters()
            emit(rep=rep, bounded=bounded, wide=wide, calibration=calibration(wide),
                 limits=[int(Path("/proc/sys/net/core/" + k + "mem_max").read_text()) for k in "wr"])
            await asyncio.wait_for(trial(lab, root, "selected", True, batch=batch), 120)
            emit(verified=batch.count, counters={k: round(v-before[k], 4) for k, v in counters().items()})

        with tempfile.TemporaryDirectory() as directory:
            await replay(lab, Path(directory), 0, False, run, bounded="wide" if wide and bounded is True else bounded)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("rep", type=int, choices=range(3))
    parser.add_argument("--wide", action="store_true")
    parser.add_argument("--split", action="store_true")
    args = parser.parse_args()
    asyncio.run(pair(args.lab.resolve(), args.rep, args.wide or args.split, args.split))
