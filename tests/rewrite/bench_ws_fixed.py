"""Cross Early Data with fixed authenticated SOCKS Fast Open in a diskless guest."""
import argparse
import asyncio
import json
import os
import struct
from pathlib import Path
import socket
import subprocess
import tempfile
from time import monotonic as now

from check_ws_nginx import HOST, UPLOAD_HOST
from bench_ws_duplex import PUBLIC, emit, recovery_stats, replay, run


def pending(lines, port):
    return sum(row[3] == "02" and row[2].endswith(f":{port:04X}")
               for line in lines for row in [line.split()] if len(row) >= 4)


class FixedExit:
    port = 19444

    def __init__(self, enabled, support):
        self.enabled = enabled
        self.support = support
        self.syn = []
        self.auth = 0
        self.active = {}
        self.traces = {}
        self.polls = {}
        self.handles = {}

    def sample(self, seq, start):
        lines = Path("/proc/net/tcp").read_text().splitlines()
        self.polls[seq] = [round(1000 * (now() - start), 3),
                           pending(lines, PUBLIC), pending(lines, self.port)]

    def start(self, seq):
        self.handles[seq] = asyncio.get_running_loop().call_later(.75, self.sample, seq, now())
        self.traces[seq] = recovery_stats()["TCPSynRetrans"]

    def connect(self, writer):
        self.active[writer].append(now())

    def received(self, writer, seq):
        self.handles.pop(seq).cancel()
        stamp = self.active.pop(writer)
        syn = recovery_stats()["TCPSynRetrans"] - self.traces[seq]
        self.traces[seq] = (stamp, syn)

    def finish(self, seq, due):
        stamp, syn = self.traces[seq]
        self.traces[seq] = [*[round((t - due) * 1000, 3) for t in stamp], syn, self.polls.pop(seq, None)]

    def closed(self, writer):
        self.active.pop(writer, None)

    def configure(self, listener, outbound):
        if self.support:
            listener.setsockopt(socket.IPPROTO_TCP, socket.TCP_FASTOPEN, 128)
        outbound["settings"]["servers"][0]["users"] = [{"user": "lab", "pass": "demo"}]
        if self.enabled:
            outbound["streamSettings"] = {"sockopt": {"tcpFastOpen": True}}

    async def authenticate(self, reader, writer):
        self.active[writer] = [now()]
        info = writer.get_extra_info("socket").getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 8)
        self.syn.append(bool(info[5] & 32))  # Linux TCPI_OPT_SYN_DATA
        version, count = await reader.readexactly(2)
        if version != 5 or 2 not in await reader.readexactly(count):
            raise ValueError("expected SOCKS password authentication")
        self.active[writer].append(now())
        writer.write(bytes([5, 2]))
        try:
            credentials = await reader.readexactly(10)
        except asyncio.IncompleteReadError as exc:
            if getattr(self, "reserve", False) and not exc.partial:
                self.expired += 1
                return False
            raise
        if credentials != b"\x01\x03lab\x04demo":
            raise ValueError("invalid synthetic credentials")
        self.active[writer].append(now())
        self.auth += 1
        writer.write(bytes([1, 0]))


class ReserveExit(FixedExit):
    def upload_received(self, writer, seq, marks):
        if seq in self.uploads:
            raise ValueError("duplicate upload")
        self.uploads[seq] = self.active.pop(writer) + marks

    def upload_finished(self, seq, due, sent, flushed, end):
        self.uploads[seq] = [round(1000 * (t - due), 3)
                             for t in [sent, flushed, end, *self.uploads[seq]]]

    def __init__(self, enabled):
        super().__init__(False, False)
        self.reserve = enabled
        self.uploads = {}
        self.expired = 0

    def options(self, home):
        self.meter = home / "reserve.counts"
        return dict(cwd=home, env=dict(os.environ, XCLI_RESERVE_METER="mapped",
                                      XCLI_RESERVE_DEMAND="strict",
                                      XCLI_RESERVE_FIXTURE="warm" if self.reserve else "off"))

    def counts(self):
        data = self.meter.read_bytes() if self.reserve else bytes(48)
        if not self.reserve and self.meter.exists():
            raise ValueError("unexpected control preparation")
        return dict(zip("HMSPFC", struct.unpack("<6Q", data)))


def link():
    rows = json.loads(subprocess.check_output(["tc", "-s", "-j", "qdisc", "show", "dev", "lo"]))
    q, = [r for r in rows if r["handle"] == "40:"]
    return q


async def experiment(lab, root, args):
    fixed = FixedExit(args.policy.startswith("fast"), not args.fallback)
    if args.reserve:
        fixed = ReserveExit(args.policy.startswith("warm"))
        fixed.sender = args.sender
    before = link()
    await run(lab, root, args.rep, args.policy, args.smoke, True, "bbr", fixed)
    if fixed.handles or fixed.polls or fixed.active or len(fixed.traces) != (20 if args.smoke else 160):
        raise ValueError("incomplete SOCKS trace")
    extra = dict(counts=fixed.counts(), expired=fixed.expired) if args.reserve else {}
    if args.sender:
        extra["uploads"] = fixed.uploads
    emit(**extra, trace=[fixed.traces[i] for i in range(len(fixed.traces))], tfo=fixed.enabled, support=fixed.support, auth=fixed.auth, syn=sum(fixed.syn),
         first=fixed.syn[0], accepted=len(fixed.syn), start=before, end=link())


DOWNSTREAM = ("fq-on", "fifo-on", "downflow-on", "downaqm-on")
UPSTREAM = ("fifo-on", "flow-on", "aqm-on", "dual-on")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("rep", type=int, choices=range(4))
    parser.add_argument("policy", choices=("base-off", "base-on", "fast-off", "fast-on", "fast-guard-on", "warm-on", "warm-off", *UPSTREAM, *DOWNSTREAM, "hostfq-on"))
    parser.add_argument("--sender", choices=("cubic", "bbr"))
    parser.add_argument("--reserve", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--fallback", action="store_true")
    args = parser.parse_args()
    if args.policy in (*UPSTREAM, *DOWNSTREAM, "hostfq-on") and not args.sender:
        parser.error("queue trial requires explicit sender")
    if args.sender and not args.reserve:
        parser.error("sender requires reserve experiment")
    if (args.policy.startswith("warm") and not args.reserve) or (
            args.reserve and (args.fallback or args.policy.startswith("fast"))):
        parser.error("inconsistent reserve mode")
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(replay(args.lab.resolve(), Path(tmp), 0, False,
                           lambda lab, root: experiment(lab, root, args), cc="bbr",
                           host=UPLOAD_HOST if args.sender else HOST))
