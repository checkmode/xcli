"""Four-worker first byte benchmark for a disposable netem guest."""
import argparse
import asyncio
import json
from pathlib import Path
import resource
import shutil
import subprocess
import tempfile
import time

from check_ws_nginx import CASES, HOST, connect, ready_connection, replay, trial


def counters():
    stats = json.loads(subprocess.check_output(["tc", "-s", "-j", "qdisc", "show", "dev", "lo"]))
    netem, = [x for x in stats if x["kind"] == "netem" and x["handle"] == "20:"]
    lines = [x.split() for x in Path("/proc/net/snmp").read_text().splitlines() if x.startswith("Tcp:")]
    tcp = dict(zip(*lines))
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return dict(packets=netem["packets"], drops=netem["drops"], retrans=int(tcp["RetransSegs"]),
                cpu_s=r.ru_utime + r.ru_stime)


class Batch:
    def __init__(self, count):
        self.count = count
        self.samples = []

    async def run(self, client, request, response):
        reader, writer = await connect(client, 7890)
        _, ready = await ready_connection(reader, writer, {})
        ready.close()
        jobs = iter(range(self.count))

        async def worker():
            for index in jobs:
                start = time.monotonic()
                reader, writer = await asyncio.open_connection(HOST, 7890)
                try:
                    writer.write(bytes.fromhex("050100"))
                    if await reader.readexactly(2) != bytes.fromhex("0500"):
                        raise ValueError("greeting")
                    writer.write(request)
                    if (await reader.readexactly(10))[:4] != response[:4]:
                        raise ValueError("connect")
                    writer.write(b"eX")
                    if await reader.readexactly(1) != b"e":
                        raise ValueError("first byte")
                    elapsed = (time.monotonic() - start) * 1000
                    if await reader.readexactly(1) != b"X":
                        raise ValueError("second byte")
                    self.samples.append((index, round(elapsed, 3)))
                finally:
                    writer.close()
                    await writer.wait_closed()

        async with asyncio.TaskGroup() as pool:
            for _ in range(4):
                pool.create_task(worker())
        await asyncio.sleep(.25)


async def series(lab, root, count):
    for rep in range(3):
        arms = CASES[:2]
        for name, _, _, enabled in (arms if rep % 2 == 0 else arms[::-1]):
            batch = Batch(count)
            before = counters()
            await asyncio.wait_for(trial(lab, root, name, enabled, batch=batch), 30 + count * .25)
            diff = {k: round(v - before[k], 4) for k, v in counters().items()}
            print(json.dumps(dict(rep=rep, enabled=enabled, samples_ms=[v for _, v in sorted(batch.samples)],
                                  **diff), separators=(",", ":")), flush=True)
            shutil.rmtree(root / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("--count", type=int, default=600)
    args = parser.parse_args()
    if args.count < 4:
        parser.error("at least four requests required")
    with tempfile.TemporaryDirectory() as directory:
        asyncio.run(replay(args.lab.resolve(), Path(directory), 0, False,
                           lambda lab, root: series(lab, root, args.count)))
