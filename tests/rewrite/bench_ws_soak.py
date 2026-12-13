"""One uninterrupted mixed-load arm inside the isolated WebSocket guest."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import tempfile
from time import monotonic as now

from bench_ws_tail import counters
from check_ws_nginx import CASES, HOST, connect, pipe, ready_connection, replay, trial

BLOCKS = tuple(i.to_bytes(4, "big") * 16384 for i in range(64))


def emit(**row):
    print(json.dumps(row, separators=(",", ":")), flush=True)


def usage():
    result = {}
    for path in Path("/proc").glob("[0-9]*/stat"):
        fields = path.read_text().split()
        name = fields[1][1:-1]
        if name in ("nginx", "mihomo", "xray"):
            cpu, rss = result.get(name, (0, 0))
            result[name] = (cpu + int(fields[13]) + int(fields[14]), rss + int(fields[23]))
    if set(result) != {"nginx", "mihomo", "xray"}:
        raise RuntimeError("missing service")
    return result


async def send(writer):
    for block in BLOCKS:
        writer.write(block)
        await writer.drain()


async def receive(reader):
    for block in BLOCKS:
        if await reader.readexactly(len(block)) != block:
            raise ValueError("bulk mismatch")


async def until(due):
    await asyncio.sleep(max(0, due - now()))


class Soak:
    def __init__(self, seconds):
        self.seconds = seconds
        self.count = 1 + 2 * seconds + 2 * (seconds // 10)

    async def serve(self, reader, writer):
        kind = await reader.readexactly(1)
        await self.respond(reader, writer, kind)

    async def respond(self, reader, writer, kind):
        if kind == b"D":
            await send(writer)
            if await reader.readexactly(1) != b"K":
                raise ValueError("download ack")
        elif kind == b"U":
            await receive(reader)
        elif kind == b"E":
            await pipe(reader, writer)
            return
        else:
            raise ValueError("unknown request")
        writer.write(b"K")
        await writer.drain()

    async def open(self, kind):
        reader, writer = await asyncio.open_connection(HOST, 7890)
        writer.write(bytes.fromhex("050100"))
        if await reader.readexactly(2) != bytes.fromhex("0500"):
            raise ValueError("SOCKS greeting")
        writer.write(self.request)
        if (await reader.readexactly(10))[:4] != self.response[:4]:
            raise ValueError("SOCKS connect")
        writer.write(kind)
        return reader, writer

    async def exchange(self, due, seq, kind):
        await until(due)
        start = now()
        async with asyncio.timeout(15):
            reader, writer = await self.open(kind)
            try:
                if kind == b"E":
                    payload = seq.to_bytes(8, "big")
                    writer.write(payload)
                    first = await reader.readexactly(1)
                    end = now()
                    if first + await reader.readexactly(7) != payload:
                        raise ValueError("short echo")
                else:
                    if kind == b"D":
                        await receive(reader)
                        writer.write(b"K")
                    else:
                        await send(writer)
                    if await reader.readexactly(1) != b"K":
                        raise ValueError("transfer confirmation")
                    end = now()
                return [round(1000 * (start - due), 3), round(1000 * (end - due), 3)]
            finally:
                writer.close()

    async def run(self, client, request, response):
        self.request, self.response = request, response
        reader, writer = await connect(client, 7890)
        _, ready = await ready_connection(reader, writer, {})
        ready.close()
        cold = now()
        reader, writer = await self.open(b"E")
        writer.write(b"hello")
        if await reader.readexactly(5) != b"hello":
            raise ValueError("initial echo")
        emit(cold_ms=round(1000 * (now() - cold), 3), hz=os.sysconf("SC_CLK_TCK"),
             page=os.sysconf("SC_PAGE_SIZE"), usage=usage())
        start = now()
        end_usage, elapsed = await self.schedule(start, reader, writer)
        emit(elapsed=elapsed, usage=end_usage)
        writer.close()
        await asyncio.sleep(.5)

    async def schedule(self, start, reader, writer):
        # A window owns measurements, not the lifetime of the next window.
        pending = asyncio.Queue()

        async def dispatch():
            for tick in range(0, self.seconds, 10):
                await until(start + tick)
                jobs = [pool.create_task(self.exchange(start + tick, tick, k)) for k in (b"D", b"U")]
                jobs.extend(pool.create_task(self.exchange(start + tick + i / 2, tick * 2 + i, b"E"))
                            for i in range(20))
                pending.put_nowait((tick, jobs))

        async def collect():
            for _ in range(self.seconds // 10):
                tick, jobs = await pending.get()
                values = await asyncio.gather(*jobs)
                times, samples, lag = await beats.get()
                emit(tick=tick, short=values[2:], bulk=values[:2], heart=times,
                     heart_lag=lag, usage=samples)

        beats = asyncio.Queue()
        async with asyncio.TaskGroup() as pool:
            pool.create_task(dispatch())
            pool.create_task(collect())
            for tick in range(0, self.seconds, 10):
                times, samples, lag = [], [], []
                for i in range(tick, tick + 10):
                    when = start + i
                    await until(when)
                    lag.append(round(1000 * (now() - when), 3))
                    data = i.to_bytes(8, "big")
                    writer.write(data)
                    if await asyncio.wait_for(reader.readexactly(8), 6) != data:
                        raise ValueError("heartbeat")
                    times.append(round(1000 * (now() - when), 3))
                    samples.append(usage())
                beats.put_nowait((times, samples, lag))
            await until(start + self.seconds)
            writer.write(b"last")
            if await asyncio.wait_for(reader.readexactly(4), 6) != b"last":
                raise ValueError("final echo")
            elapsed = round(now() - start, 4)
        return usage(), elapsed


async def arm(lab, root, seconds, enabled):
    batch = Soak(seconds)
    before = counters()
    await asyncio.wait_for(trial(lab, root, CASES[int(enabled)][0], enabled, batch=batch), seconds + 60)
    emit(enabled=enabled, verified=batch.count,
         counters={k: round(v - before[k], 4) for k, v in counters().items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("--seconds", type=int, default=1800)
    parser.add_argument("--early", action="store_true")
    args = parser.parse_args()
    if args.seconds < 10 or args.seconds % 10:
        parser.error("duration must be a positive multiple of ten")
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(replay(args.lab.resolve(), Path(tmp), 0, False,
                           lambda lab, root: arm(lab, root, args.seconds, args.early)))
