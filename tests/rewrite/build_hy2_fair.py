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


def verify_window(src, tmp, spec, floor, expect_recall, expect_headroom=False):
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
    for _, row := range []struct { rtt time.Duration; want congestion.ByteCount }{
        {40, 50000}, {145, W145}, {400, W400},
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
        if sender.GetCongestionWindow() != 500000 { t.Fatal("changed nominal window") }
    }
}
"""
    cases = cases.replace("W145", "145000" if floor else "50000").replace(
        "W400", "160000" if floor else "50000"
    )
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
    if expect_headroom and "--- PASS: TestHeadroom " not in result.stdout:
        raise ValueError("missing headroom test")
    if expect_recall and "--- PASS: TestRecall " not in result.stdout:
        raise ValueError("missing recovery test")
    if "--- PASS: TestSharedWindow " not in result.stdout:
        raise ValueError("window test did not execute")


def pair(source, out, arch, floor, recall=False, confirm=False, trace=False, headroom=False, tail=False, backoff=False):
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
        if headroom or tail or backoff:
            import hy2_headroom

            hy2_headroom.patch(tmp, tail or backoff, backoff)
        if trace:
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
        if recall or confirm:
            import hy2_recall

            hy2_recall.patch(tmp, confirm)
        if floor:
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
        verify_window(src, tmp, spec, floor, recall or confirm, headroom or tail or backoff)
        for name, flags in (("stock", []), ("candidate", ["-overlay", spec])):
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
    variants.add_argument("--floor", action="store_true")
    variants.add_argument("--recall", action="store_true")
    variants.add_argument("--confirm", action="store_true")
    variants.add_argument("--trace-rate", action="store_true")
    variants.add_argument("--headroom", action="store_true")
    variants.add_argument("--tail", action="store_true")
    variants.add_argument("--backoff", action="store_true")
    args = parser.parse_args()
    pair(args.source, args.out, args.arch, args.floor, args.recall, args.confirm, args.trace_rate, args.headroom, args.tail, args.backoff)
