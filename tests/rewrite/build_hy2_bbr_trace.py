"""Build a Linux-only diagnostic client from the pinned Xray module."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

DIGEST = "2d4bf68f3479382dd22f5de133cc36235cbe4fe07be8f9057d4f6c9e6837d170"


def overlay(source):
    if hashlib.sha256(source).hexdigest() != DIGEST:
        raise ValueError("unexpected BBR sender")
    s = source.decode().replace('import (', 'import (\n "golang.org/x/sys/unix"', 1)
    for key, event in [
        ("b.minRtt = sampleMinRtt", 'traceMin("sample", b, now, sampleMinRtt, minRttExpired)'),
        ("b.mode = bbrModeProbeRtt", 'traceMin("enter", b, now, 0, true)'),
        ("b.minRttTimestamp = now\n\t\t\t\tif b.debug", 'traceMin("exit", b, now, 0, false)'),
    ]:
        if s.count(key) != 1:
            raise ValueError(key)
        s = s.replace(key, event + "\n" + key)
    return s + r"""
func traceMin(event string, b *bbrSender, now monotime.Time, sample time.Duration, expired bool) {
    var ts unix.Timespec
    if err := unix.ClockGettime(unix.CLOCK_MONOTONIC, &ts); err != nil { panic(err) }
    age := time.Duration(0)
    if b.minRtt != 0 { age = now.Sub(b.minRttTimestamp) }
    fmt.Printf("LAB_MIN %d %s %d %d %d %t %t\n", ts.Nano(), event, age, b.minRtt, sample, expired, b.exitingQuiescence)
}
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    root = args.module.resolve()
    out = args.out.absolute()
    if out.exists() or out.is_symlink():
        parser.error("choose a fresh output path")
    with tempfile.TemporaryDirectory() as tmp:
        root = shutil.copytree(root, Path(tmp).resolve() / "source")
        src = root / "transport/internet/hysteria/congestion/bbr/bbr_sender.go"
        go = Path(tmp) / "trace.go"
        go.write_text(overlay(src.read_bytes()))
        spec = go.with_suffix(".json")
        spec.write_text(json.dumps({"Replace": {str(src): str(go)}}))
        subprocess.run(["go", "build", "-mod=readonly", "-trimpath", "-buildvcs=false",
                        "-overlay", str(spec), "-o", str(out), "./main"], cwd=root, check=True,
                       env=dict(os.environ, GOOS="linux", GOARCH="arm64", CGO_ENABLED="0",
                                GOWORK="off", GOTOOLCHAIN="local"))
