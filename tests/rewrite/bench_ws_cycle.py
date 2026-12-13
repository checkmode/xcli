"""Exercise two transient Fast Open outages in one isolated Linux guest."""
import argparse
import asyncio
import os
from pathlib import Path
import subprocess
import tempfile
from time import monotonic as now

from bench_ws_duplex import Congestion, emit, replay, trial, stats, until, recovery_stats
from bench_ws_fixed import FixedExit, link

# One second before a new eight-second window, after all scheduled dials.
EDGES = {4: True, 12: False, 44: True}
CYCLES = 3


def toggle(enabled):
    if os.getppid() != 1 or os.listdir("/sys/class/net") != ["lo"]:
        raise RuntimeError("disposable loopback guest required")
    command = "add" if enabled else "del"
    args = f"tc filter {command} dev lo parent 1: protocol ip prio 1".split()
    if enabled:
        args.extend(("u32 match ip protocol 6 0xff match ip dport 19444 0xffff "
                     "match u8 0x45 0xff at 0 match u8 0x02 0x12 at 33 "
                     "match u8 0xc0 0xc0 at 32 flowid 1:5").split())
    subprocess.run(args, check=True)


class Cycle(Congestion):
    def __init__(self, rep):
        super().__init__(rep)
        self.cc = "bbr"
        self.modes *= CYCLES
        self.seconds = self.period * len(self.modes)
        self.count = 1 + (self.count - 1) * CYCLES
        self.fixed_exit = FixedExit(os.environ["XCLI_LAB_TFO_GUARD"] != "plain", True)

    async def transitions(self, start):
        fixed = self.fixed_exit
        for edge in range(1, len(self.modes) + 1):
            await until(start + edge * self.period - 1)
            if edge in EDGES:
                toggle(EDGES[edge])
            emit(edge=edge, accepted=len(fixed.syn), auth=fixed.auth, syn=sum(fixed.syn),
                 drops=stats()["50:"]["drops"], time=round(now() - start, 4))

    async def schedule(self, start, reader, writer):
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(self.transitions(start))
            traffic = tasks.create_task(super().schedule(start, reader, writer))
        return traffic.result()


async def experiment(lab, root, args):
    batch = Cycle(args.rep)
    fixed = batch.fixed_exit
    initial = recovery_stats()
    emit(rep=args.rep, guard=os.environ["XCLI_LAB_TFO_GUARD"], before=stats(), exit_start=link())
    await asyncio.wait_for(trial(lab, root, "selected", True, batch=batch), batch.seconds + 40)
    if fixed.active or fixed.handles or fixed.polls:
        raise RuntimeError("unclosed trace")
    ids = range(10 * len(batch.modes))
    emit(verified=batch.count, auth=fixed.auth, accepted=len(fixed.syn), syn=sum(fixed.syn),
         after=stats(), exit_end=link(), recovery={k: v-initial[k] for k,v in recovery_stats().items()})
    for i in ids:
        emit(seq=i, phase=batch.timings[i], trace=fixed.traces[i])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("rep", type=int, choices=range(4))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(replay(args.lab.resolve(), Path(tmp), 0, False,
                           lambda lab, root: experiment(lab, root, args), cc="bbr"))
