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
from bench_ws_soak import BLOCKS, send
from check_ws_nginx import PUBLIC, replay, trial


def stats():
    rows = json.loads(subprocess.check_output(["tc", "-s", "-j", "qdisc", "show", "dev", "lo"]))
    return {r["handle"]: r for r in rows if r["handle"] not in ("1:", "0:", "40:")}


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


class Phases(Duplex):
    """Use the guest monotonic clock at both ends of each synthetic request."""

    def __init__(self, rep):
        super().__init__(rep)
        self.fixed_exit = None
        self.arrivals = {}
        self.timings = {}

    async def respond(self, reader, writer, kind):
        if kind == b"T" and getattr(self.fixed_exit, "sender", None):
            seq = (await reader.readexactly(1))[0]
            marks = [now()]
            for block in BLOCKS:
                if await reader.readexactly(len(block)) != block:
                    raise ValueError("upload mismatch")
                marks.append(now())
            self.fixed_exit.upload_received(writer, seq, marks)
            writer.write(b"K")
            await writer.drain()
            return
        if kind != b"S":
            return await super().respond(reader, writer, kind)
        payload = await reader.readexactly(8)
        seq = int.from_bytes(payload, "big")
        if seq in self.arrivals:
            raise ValueError("duplicate short request")
        self.arrivals[seq] = now()
        writer.write(payload)
        if self.fixed_exit:
            self.fixed_exit.received(writer, seq)
        await writer.drain()

    async def exchange(self, due, seq, kind):
        if kind == b"U" and getattr(self.fixed_exit, "sender", None):
            await until(due)
            start = now()
            async with asyncio.timeout(15):
                reader, writer = await self.open(b"T")
                try:
                    sent = now()
                    writer.write(bytes([seq]))
                    await send(writer)
                    flushed = now()
                    if await reader.readexactly(1) != b"K":
                        raise ValueError("upload confirmation")
                    end = now()
                    self.fixed_exit.upload_finished(seq, due, sent, flushed, end)
                    return [round(1000 * (x - due), 3) for x in (start, end)]
                finally:
                    writer.close()
        if kind != b"E":
            return await super().exchange(due, seq, kind)
        await until(due)
        start = now()
        async with asyncio.timeout(15):
            if self.fixed_exit:
                self.fixed_exit.start(seq)
            reader, writer = await self.open(b"S")
            try:
                payload = seq.to_bytes(8, "big")
                sent = now()
                writer.write(payload)
                first = await reader.readexactly(1)
                end = now()
                if first + await reader.readexactly(7) != payload:
                    raise ValueError("short echo")
                if self.fixed_exit:
                    self.fixed_exit.finish(seq, due)
                arrived = self.arrivals[seq]
                self.timings[seq] = [round(1000 * (x - due), 3) for x in (sent, arrived)]
                return [round(1000 * (x - due), 3) for x in (start, end)]
            finally:
                writer.close()


def observed_cc(direction):
    output = subprocess.check_output(["/ss", "-tinH", "state", "established", direction, "=", f":{PUBLIC}"],
                                     text=True)
    names = [line.split()[0] for line in output.splitlines() if line.startswith("\t")]
    if len(names) != 1 or names[0] not in ("cubic", "bbr"):
        raise ValueError("expected one persistent test connection")
    return names[0]


class Congestion(Phases):
    async def schedule(self, start, reader, writer):
        server, client = observed_cc("sport"), observed_cc("dport")
        if server != self.cc or client != (getattr(self.fixed_exit, "sender", None) or "cubic"):
            raise RuntimeError("unexpected test connection algorithms")
        emit(server_cc=server, client_cc=client)
        return await super().schedule(now(), reader, writer)


ALGORITHMS = ("clean-cubic", "clean-bbr", "loss-cubic", "loss-bbr")
FACTORS = ("clean-off", "clean-on", "loss-off", "loss-on")


def recovery_stats():
    names = ("TCPTimeouts", "TCPFastRetrans", "TCPLostRetransmit", "TCPDSACKRecv",
             "TCPDSACKUndo", "TCPSpuriousRTOs", "TCPLossProbes", "TCPLossProbeRecovery",
             "TCPSynRetrans", "TCPRetransFail", "TCPBacklogDrop", "TCPRcvQDrop",
             "TCPSpuriousRtxHostQueues", "TCPDelivered", "TCPOFOQueue", "TCPDSACKIgnoredNoUndo")
    rows = [line.split() for line in Path("/proc/net/netstat").read_text().splitlines()
            if line.startswith("TcpExt:")]
    fields = dict(zip(*rows, strict=True))
    return {name: int(fields[name]) for name in names}


async def run(lab, root, rep, mode, smoke, recovery=False, cc=None, fixed=None):
    if cc:
        batch = Congestion(rep)
        batch.cc = cc
    else:
        batch = Phases(rep) if mode in FACTORS else Duplex(rep)
    batch.fixed_exit = fixed
    early = not mode.endswith("-off")
    if mode in ('shared', 'separate'):
        batch.period = 5
        batch.seconds = len(batch.modes) * batch.period
    if smoke:
        batch.modes = ["DU", "D"]
        batch.seconds = 2 * batch.period
        batch.count = 24
    if recovery:
        initial = recovery_stats()
    before = counters()
    emit(rep=rep, policy=mode, before=stats())
    await asyncio.wait_for(trial(lab, root, "selected" if early else "control", early, batch=batch), batch.seconds + 40)
    if isinstance(batch, Phases):
        emit(early=early, phases=[batch.timings[i] for i in range(10 * len(batch.modes))])
    if recovery:
        emit(recovery={k: v - initial[k] for k, v in recovery_stats().items()})
    emit(verified=batch.count, after=stats(), retrans=counters()["retrans"] - before["retrans"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("rep", type=int, choices=range(4))
    parser.add_argument("policy", choices=("fifo", "down", "both", "fair", "shared", "separate", *FACTORS, *ALGORITHMS))
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--recovery", action="store_true")
    parser.add_argument("--bbr-listener", action="store_true")
    args = parser.parse_args()
    if args.bbr_listener and args.policy not in FACTORS:
        parser.error("--bbr-listener requires a handshake profile")
    cc = args.policy.split("-")[1] if args.policy in ALGORITHMS else None
    if args.bbr_listener:
        cc = "bbr"
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(replay(args.lab.resolve(), Path(tmp), 0, False,
                           lambda lab, root: run(lab, root, args.rep, args.policy, args.smoke, args.recovery, cc), cc=cc))
