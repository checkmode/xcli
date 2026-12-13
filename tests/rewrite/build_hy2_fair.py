"""Build the Linux shared-FIFO test pair from the verified source. Lab only."""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "rewrite/core"))
import build


CADENCE = ("cadence", "half-step")
RESERVE_VARIANTS = (*CADENCE, "rtt-credit", "rebound", "ceiling", "flight-ceiling", "reserve", "short-ack", "flight-trace", "sustained", "limited", "gate")
DRAIN_VARIANTS = ("drain", *RESERVE_VARIANTS)

TESTS = {
    **{v: ("TestDrain", "TestReserve", "TestDelayCeiling", "TestDecisionInterval") for v in CADENCE},
    "rtt-credit": ("TestDrain", "TestReserve", "TestDelayCeiling", "TestRebound"),
    "rebound": ("TestDrain", "TestReserve", "TestDelayCeiling", "TestRebound"),
    "ceiling": ("TestDrain", "TestReserve", "TestDelayCeiling"),
    "flight-ceiling": ("TestDrain", "TestReserve", "TestDelayCeiling"),
    "gate": ("TestDrain", "TestReserve", "TestSustained", "TestLimited", "TestGrowthGate"),
    "limited": ("TestDrain", "TestReserve", "TestSustained", "TestLimited"),
    "sustained": ("TestDrain", "TestReserve", "TestSustained"),
    "flight-trace": ("TestDrain", "TestReserve"),
    "short-ack": ("TestDrain", "TestReserve", "TestShortAck"),
    "floor": (),
    "drain": ("TestDrain",),
    "reserve": ("TestDrain", "TestReserve"),
    "recall": ("TestRecall",),
    "confirm": ("TestRecall",),
    "trace-rate": (),
    "headroom": ("TestHeadroom",),
    "tail": ("TestHeadroom", "TestTailSample"),
    "backoff": ("TestHeadroom", "TestTailSample", "TestProbeBackoff"),
    "relief": ("TestRelief",),
    "dual": ("TestRelief", "TestTwoSamples"),
    "guarded": ("TestRelief", "TestGuarded"),
}


def verify_window(src, tmp, spec, variant):
    floor = variant == "floor"
    test = tmp / "bounded_test.go"
    cases = """
type queuedRTT struct {
    congestion.RTTStatsProvider
    smooth time.Duration
}
func (q queuedRTT) MinRTT() time.Duration { return 40*time.Millisecond }
func (q queuedRTT) SmoothedRTT() time.Duration { return q.smooth }

func TestSharedWindow(t *testing.T) {
    t.Setenv("XCLI_HY2_PACING", "bounded-port:443")
    sender := NewPortSender(10000000, false, 443)
    control := NewPortSender(10000000, false, 444)
    for _, row := range []struct { rtt time.Duration; want, nominal congestion.ByteCount }{
        {40, 50000, WBASE}, {145, W145, WHIGH}, {400, W400, WHIGH},
    } {
        rtt := queuedRTT{smooth:row.rtt*time.Millisecond}
        sender.SetRTTStatsProvider(rtt)
        control.SetRTTStatsProvider(rtt)
        sender.bounded.rate = 1000000
        if got := sender.GetCongestionWindow(); got != row.want {
            t.Fatalf("at %d ms got %d bytes want %d", row.rtt, got, row.want)
        }
        if control.GetCongestionWindow() != congestion.ByteCount(20000*row.rtt) {
            t.Fatal("changed the control listener")
        }
        sender.bounded.rate = 10000000
        if sender.GetCongestionWindow() != row.nominal { t.Fatal("unexpected nominal window",row) }
    }
}
"""
    cases = cases.replace("W145", "145000" if floor else "50000").replace(
        "W400", "160000" if floor else "50000"
    )
    cases = cases.replace("WBASE", "450000" if variant in RESERVE_VARIANTS else "500000")
    cases = cases.replace("WHIGH", "400000" if variant in DRAIN_VARIANTS else "500000")
    test.write_text(test.read_text() + cases)
    env = dict(os.environ, GOENV="off", GOFLAGS="", GOTOOLCHAIN="local", GOWORK="off")
    result = subprocess.run(
        [
            "go",
            "test",
            "-mod=readonly",
            "-race",
            "-count=1",
            "-v",
            "-overlay",
            spec,
            "./" + str(build.BRUTAL),
        ],
        cwd=src,
        env=env,
        stdout=subprocess.PIPE,
        text=True,
    )
    print(result.stdout)
    result.check_returncode()
    for name in ("TestSharedWindow", *TESTS.get(variant, ())):
        if f"--- PASS: {name} " not in result.stdout:
            raise ValueError(f"missing Go test {name}")


def pair(source, out, arch, variant=None):
    if variant is not None and variant not in TESTS:
        raise ValueError("unknown build variant")
    build.verify(source)
    env = dict(
        os.environ,
        GOWORK="off",
        GOFLAGS="",
        GOTOOLCHAIN="local",
        GOENV="off",
        CGO_ENABLED="0",
        GOOS="linux",
        GOARCH=arch,
        GOAMD64="v1",
        GOARM64="v8.0",
    )
    if subprocess.check_output(["go", "env", "GOVERSION"], env=env, text=True).strip() != "go1.27.5":
        raise ValueError("expected Go 1.27.5")
    out.mkdir()
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory).resolve()
        src = Path(shutil.copytree(source, tmp / "core", symlinks=True))
        build.verify(src)
        spec = build.overlay(src, tmp)
        if variant in ("headroom", "tail", "backoff"):
            import hy2_headroom

            hy2_headroom.patch(tmp, variant != "headroom", variant == "backoff")
        if variant in ("relief", "dual", "guarded"):
            import hy2_relief

            hy2_relief.patch(tmp, dual=variant == "dual", guarded=variant == "guarded")
        if variant == "trace-rate":
            path = tmp / "brutal.go"
            body = build.replace(path.read_text(), "import (", 'import (\n "golang.org/x/sys/unix"')
            anchor = "delay := smooth - base"
            body = build.replace(body, anchor, anchor + """
    old := d.rate
    defer func() {
        var ts unix.Timespec
        if err := unix.ClockGettime(unix.CLOCK_MONOTONIC, &ts); err != nil { panic(err) }
        fmt.Printf("LAB_RATE %d %d %d %d %d %d %d\\n",
            ts.Nano(), elapsed, base, smooth, old, delivered, d.rate)
    }()
""")
            path.write_text(body)
            subprocess.run(["gofmt", "-w", path], check=True)
        if variant in ("recall", "confirm"):
            import hy2_recall

            hy2_recall.patch(tmp, variant == "confirm")
        if variant in DRAIN_VARIANTS:
            import hy2_drain

            hy2_drain.patch(tmp, proactive=variant in RESERVE_VARIANTS)
        if variant in (*CADENCE, "rtt-credit", "rebound", "ceiling", "flight-ceiling"):
            import hy2_ceiling

            hy2_ceiling.patch(tmp, flight=variant == "flight-ceiling")
            if variant in ("rebound","rtt-credit"):
                hy2_ceiling.rebound(tmp)
            if variant in CADENCE:
                hy2_ceiling.cadence(tmp, half=variant == "half-step")
        if variant in ("sustained", "limited", "gate"):
            import hy2_sustained

            hy2_sustained.patch(tmp)
        if variant in ("limited", "gate"):
            import hy2_limited

            hy2_limited.patch(tmp)
        if variant == "gate":
            import hy2_gate

            hy2_gate.patch(tmp)
        if variant == "flight-trace":
            import hy2_flight_trace

            hy2_flight_trace.patch(tmp)
        if variant == "short-ack":
            import hy2_short_ack

            hy2_short_ack.patch(tmp)
        if variant == "floor":
            path = tmp / "brutal.go"
            anchor = "if cwnd < b.maxDatagramSize"
            path.write_text(
                build.replace(
                    path.read_text(),
                    anchor,
                    """// A rate floor without a flight floor can still starve on a long queue.
    // Admit up to one smoothed RTT at the existing minimum rate.
    if b.bounded != nil && b.rttStats.MinRTT() > 0 {
        span := min(rtt, 4*b.rttStats.MinRTT())
        cwnd = max(cwnd, congestion.ByteCount(float64(b.bps/10)*span.Seconds()))
    }
    """ + anchor,
                )
            )
            subprocess.run(["gofmt", "-w", path], check=True)
        verify_window(src, tmp, spec, variant)
        flags = ["-overlay", spec]
        if variant == "rtt-credit":
            import hy2_rtt_credit
            flags.append(hy2_rtt_credit.prepare(src, tmp))
        for name, flags in (("stock", []), ("candidate", flags)):
            binary = out.resolve() / name
            subprocess.run(
                [
                    "go",
                    "build",
                    "-mod=readonly",
                    "-trimpath",
                    "-buildvcs=false",
                    *flags,
                    "-o",
                    binary,
                    "./main",
                ],
                env=env,
                cwd=src,
                check=True,
            )
            data = binary.read_bytes()
            if (b"bounded-port:" in data) != (name == "candidate"):
                raise ValueError("incorrect listener selection build")
            print(name, hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--arch", choices=("amd64", "arm64"), required=True)
    variants = parser.add_mutually_exclusive_group()
    for name in TESTS:
        variants.add_argument("--" + name, action="store_const", dest="variant", const=name)
    args = parser.parse_args()
    pair(args.source, args.out, args.arch, args.variant)
