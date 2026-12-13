"""Paired directional queue comparison in a diskless guest with loopback only."""
import argparse
import asyncio
import json
from pathlib import Path
import subprocess
import tempfile
from time import monotonic as now

from bench_ws_direction import Direction, emit, until
from bench_ws_tail import counters
from check_ws_nginx import replay, trial


def stats():
    rows = json.loads(subprocess.check_output(["tc", "-s", "-j", "qdisc", "show", "dev", "lo"]))
    return {r["handle"]: r for r in rows if r["handle"] not in ("1:", "0:")}


class Duplex(Direction):
    period = 8

    def __init__(self, rep):
        super().__init__(rep)
        self.seconds = self.period * len(self.modes)

    @staticmethod
    async def sample_queue(due):
        await until(due + .45)
        start = now()
        counts = stats()
        return dict(start=round(1000 * (start - due), 3), end=round(1000 * (now() - due), 3),
                    backlog={k: q["backlog"] for k, q in counts.items()})


async def run(lab, root, rep, mode, smoke):
    batch = Duplex(rep)
    if mode in ('shared', 'separate'):
        batch.period = 5
        batch.seconds = len(batch.modes) * batch.period
    if smoke:
        batch.modes = ["DU", "D"]
        batch.seconds = 2 * batch.period
        batch.count = 24
    before = counters()
    emit(rep=rep, policy=mode, before=stats())
    await asyncio.wait_for(trial(lab, root, "selected", True, batch=batch), batch.seconds + 40)
    emit(verified=batch.count, after=stats(), retrans=counters()["retrans"] - before["retrans"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("rep", type=int, choices=range(4))
    parser.add_argument("policy", choices=("fifo", "down", "both", "fair", "shared", "separate"))
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(replay(args.lab.resolve(), Path(tmp), 0, False,
                           lambda lab, root: run(lab, root, args.rep, args.policy, args.smoke)))
