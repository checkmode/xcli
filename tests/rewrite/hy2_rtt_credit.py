"""Pinned lab-only QUIC stream growth trace and RTT budget."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess

import build
from build_credit import MODULE, SHA


def prepare(src, tmp):
    origin = Path(subprocess.check_output(
        ["go","list","-mod=readonly","-m","-f","{{.Dir}}",MODULE],cwd=src,text=True).strip())
    name = "flow_controller_stream.go"
    raw = (origin/name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("unexpected quic-go revision")
    root = tmp/"quic"
    shutil.copytree(origin,root,ignore=shutil.ignore_patterns("*_test.go",name),copy_function=shutil.copyfile)
    root.chmod(0o700)
    text = build.replace(raw.decode(), 'import (', '''import (
    "os"
    "time"
    "golang.org/x/sys/unix"''')
    text = build.replace(text, "offset := c.getWindowUpdate(now)", r"""
    // Only this stream's initial 640 KiB window is eligible. Temporarily
    // constrain native growth, never retract already advertised credit.
    originalMax := c.maxReceiveWindowSize
    if labCredit == "rtt" && originalMax == 8<<20 && oldWindowSize >= 640<<10 {
        c.maxReceiveWindowSize = labGrowthLimit(oldWindowSize, originalMax, c.rttStats.MinRTT())
    }
    offset := c.getWindowUpdate(now)
    c.maxReceiveWindowSize = originalMax
    if offset > 0 && (labCredit=="trace" || labCredit=="rtt") {
        var ts unix.Timespec
        if err:=unix.ClockGettime(unix.CLOCK_MONOTONIC,&ts); err!=nil {panic(err)}
        fmt.Printf("LAB_CREDIT %d %d %d %d %d %d %d %d\n", ts.Nano(), c.streamID,
            c.bytesRead, oldWindowSize, c.receiveWindowSize, offset,
            c.rttStats.MinRTT(), c.rttStats.SmoothedRTT())
    }""")
    text += """
var labCredit = os.Getenv("XCLI_LAB_CREDIT")

// A nominal 60 Mbit/s budget is a lab assumption, not a capacity estimate.
func labGrowthLimit(current, maximum protocol.ByteCount, base time.Duration) protocol.ByteCount {
    if base<=0 || base>=2*time.Second {return maximum}
    budget:=protocol.ByteCount(base.Nanoseconds()*7500000/1000000000)
    return min(maximum,max(current,budget))
}
"""
    (root/name).write_text(text)
    test = root/"lab_growth_test.go"
    test.write_text("""package quic
import ("testing"; "time"; "github.com/apernet/quic-go/internal/protocol")
func TestLabGrowthLimit(t *testing.T) {
    for _,tc:=range []struct{ms time.Duration; current,want protocol.ByteCount}{
        {0,655360,8388608},{40,655360,655360},{100,655360,750000},
        {160,655360,1200000},{100,1200000,1200000},{1800,655360,8388608},
        {3000,655360,8388608},
    }{
        if got:=labGrowthLimit(tc.current,8<<20,tc.ms*time.Millisecond);got!=tc.want {t.Fatal(tc,got)}
    }
}
""")
    subprocess.run(["gofmt","-w",root/name,test],check=True)
    mod = tmp/"rtt.mod"
    shutil.copyfile(src/"go.mod",mod)
    shutil.copyfile(src/"go.sum",tmp/"rtt.sum")
    flag = "-modfile="+str(mod)
    subprocess.run(["go","mod","edit",flag,"-replace="+MODULE+"=../quic"],cwd=src,check=True)
    subprocess.run(["go","test",flag,"-mod=readonly","-race","-count=1","-v",MODULE],
                   cwd=src,env=dict(os.environ,GOWORK="off"),check=True)
    return flag
