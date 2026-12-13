"""Cross Early Data with fixed authenticated SOCKS Fast Open in a diskless guest."""
import argparse
import asyncio
import json
from pathlib import Path
import socket
import subprocess
import tempfile

from bench_ws_duplex import emit, replay, run


class FixedExit:
    port = 19444

    def __init__(self, enabled, support):
        self.enabled = enabled
        self.support = support
        self.syn = []
        self.auth = 0

    def configure(self, listener, outbound):
        if self.support:
            listener.setsockopt(socket.IPPROTO_TCP, socket.TCP_FASTOPEN, 128)
        outbound["settings"]["servers"][0]["users"] = [{"user": "lab", "pass": "demo"}]
        if self.enabled:
            outbound["streamSettings"] = {"sockopt": {"tcpFastOpen": True}}

    async def authenticate(self, reader, writer):
        info = writer.get_extra_info("socket").getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 8)
        self.syn.append(bool(info[5] & 32))  # Linux TCPI_OPT_SYN_DATA
        version, count = await reader.readexactly(2)
        if version != 5 or 2 not in await reader.readexactly(count):
            raise ValueError("expected SOCKS password authentication")
        writer.write(bytes([5, 2]))
        if await reader.readexactly(10) != b"\x01\x03lab\x04demo":
            raise ValueError("invalid synthetic credentials")
        self.auth += 1
        writer.write(bytes([1, 0]))


def link():
    rows = json.loads(subprocess.check_output(["tc", "-s", "-j", "qdisc", "show", "dev", "lo"]))
    q, = [r for r in rows if r["handle"] == "40:"]
    return q


async def experiment(lab, root, args):
    fixed = FixedExit(args.policy.startswith("fast"), not args.fallback)
    before = link()
    await run(lab, root, args.rep, args.policy, args.smoke, True, "bbr", fixed)
    emit(tfo=fixed.enabled, support=fixed.support, auth=fixed.auth, syn=sum(fixed.syn),
         first=fixed.syn[0], accepted=len(fixed.syn), start=before, end=link())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("rep", type=int, choices=range(4))
    parser.add_argument("policy", choices=("base-off", "base-on", "fast-off", "fast-on"))
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--fallback", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(replay(args.lab.resolve(), Path(tmp), 0, False,
                           lambda lab, root: experiment(lab, root, args), cc="bbr"))
