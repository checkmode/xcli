"""Isolate the effect of access-link scheduling on a separate interactive user."""

import argparse
from collections import deque
import hashlib
import json
from pathlib import Path

from hy2_fair import trial


class FairQueue:
    """Two queues share one non-preemptive serializer and one service budget."""

    def __init__(self):
        self.pending = [deque(), deque()]
        self.work = [0.0, 0.0]
        self.busy_until = 0.0
        self.virtual = 0.0

    def advance(self, t, wire):
        while self.busy_until <= t:
            active = [q for q in self.pending if q]
            if not active:
                return
            queue = min(active, key=lambda q: q[0][0])
            self.virtual, i, cost, packet = queue.popleft()
            self.work[i] = max(0.0, self.work[i] - cost)
            self.busy_until += cost
            wire.append((self.busy_until + 0.020, *packet))

    def offer(self, t, i, cost, packet, wire):
        self.advance(t, wire)
        self.busy_until = max(t, self.busy_until)
        q = self.pending[i]
        finish = (q[-1][0] if q else self.virtual) + cost
        q.append((finish, i, cost, packet))
        self.work[i] += cost
        dropped = []
        while self.busy_until - t + sum(self.work) > 0.105:
            victim = max((0, 1), key=self.work.__getitem__)
            _, _, size, _ = self.pending[victim].pop()
            self.work[victim] = max(0.0, self.work[victim] - size)
            dropped.append(victim)
        self.advance(t, wire)
        return dropped


def plan():
    modes = ("off", "both", "bulk", "light")
    for rep in range(3):
        for role in (modes[::-1] if rep == 1 else modes):
            bulk = (rep + modes.index(role) // 2) % 2
            mode = {"bulk": str(bulk), "light": str(1 - bulk)}.get(role, role)
            first = (rep + modes.index(role)) % 2 == 1
            for fair in (first, not first):
                yield role, bulk, mode, fair


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument(
        "--pair",
        type=int,
        choices=range(1, 13),
        action="append",
        help="repeat both arms of a one-based pair after timing rejection",
    )
    args = parser.parse_args()
    identity = {
        k: hashlib.sha256(getattr(args, k).read_bytes()).hexdigest() for k in ("stock", "candidate")
    }
    for index, (role, bulk, mode, fair) in enumerate(plan()):
        if args.pair and index // 2 + 1 not in args.pair:
            continue
        row = trial(
            args.stock.resolve(),
            args.candidate.resolve(),
            mode,
            False,
            bulk=bulk,
            scheduler=FairQueue() if fair else None,
        )
        print(json.dumps(dict(identity=identity, role=role, bulk=bulk, fair=fair, **row)), flush=True)
