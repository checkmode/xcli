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
    conn = root/"flow_controller_connection.go"
    if hashlib.sha256(conn.read_bytes()).hexdigest() != "9217ede3b4adce79d31665acd066033a89270a415985c38efc520415e81d7c53":
        raise ValueError("unexpected QUIC connection controller")
    conn.write_text(build.replace(conn.read_text(), "type connectionFlowController struct {",
        """type connectionFlowController struct {
            labMu sync.Mutex
            labWhen monotime.Time
            labHint protocol.ByteCount"""))
    text = build.replace(raw.decode(), 'import (', '''import (
    "os"
    "time"
    "golang.org/x/sys/unix"''')
    text = build.replace(text, "type streamFlowController struct {", """type streamFlowController struct {
        labSeed protocol.ByteCount
        labLast, labPrev protocol.ByteCount
        labStart monotime.Time
        labBytes protocol.ByteCount
        labLimit protocol.ByteCount""")
    text = build.replace(text, "offset := c.getWindowUpdate(now)", r"""
    // Bound native growth without retracting advertised credit.
    originalMax := c.maxReceiveWindowSize
    if labCredit == "rtt" && originalMax == 8<<20 && oldWindowSize >= 640<<10 {
        c.maxReceiveWindowSize = labGrowthLimit(oldWindowSize, originalMax, c.rttStats.MinRTT())
    }
    if (labCredit == "measured" || labCredit == "burst" || labCredit == "hint") && originalMax == 8<<20 && oldWindowSize >= 384<<10 && c.hasWindowUpdate() {
        c.maxReceiveWindowSize = c.labMeasuredLimit(now,c.rttStats.MinRTT(),labCredit!="measured")
        if labCredit=="hint" {
            c.maxReceiveWindowSize=c.labApplyHint(now,c.maxReceiveWindowSize)
        }
    }
    offset := c.getWindowUpdate(now)
    c.maxReceiveWindowSize = originalMax
    if offset > 0 && (labCredit=="trace" || labCredit=="rtt" || labCredit=="measured" || labCredit=="burst" || labCredit=="hint") {
        var ts unix.Timespec
        if err:=unix.ClockGettime(unix.CLOCK_MONOTONIC,&ts); err!=nil {panic(err)}
        fmt.Printf("LAB_CREDIT %d %d %d %d %d %d %d %d\n", ts.Nano(), c.streamID,
            c.bytesRead, oldWindowSize, c.receiveWindowSize, offset,
            c.rttStats.MinRTT(), c.rttStats.SmoothedRTT())
    }""")
    text += """
// Limit reuse to the same connection and to the first 2 MiB of a new stream.
// Require a fresh interval on that stream before trusting a cached estimate.
func (c *streamFlowController) labApplyHint(now monotime.Time, limit protocol.ByteCount) protocol.ByteCount {
    conn := c.connection
    if c.bytesRead >= 4<<20 && c.labLimit > 0 {
        conn.labMu.Lock()
        if now > conn.labWhen {
            conn.labWhen,conn.labHint = now,c.labLimit
        }
        conn.labMu.Unlock()
    }
    if c.bytesRead >= 2<<20 || c.labLast == 0 || c.labSeed < 0 {return limit}
    if c.labSeed == 0 {
        conn.labMu.Lock()
        age,estimate := now.Sub(conn.labWhen),conn.labHint
        conn.labMu.Unlock()
        c.labSeed = -1
        if age > 0 && age <= 35*time.Second && estimate > c.receiveWindowSize {
            c.labSeed = min(estimate,c.labLast,2<<20)
            fmt.Printf("LAB_HINT %d %d %d %d %d\\n",c.streamID,age,estimate,c.labLast,c.labSeed)
        }
    }
    return max(limit,c.labSeed)
}

// Sample only consumption between grant decisions. Keep each stream independent.
func (c *streamFlowController) labMeasuredLimit(now monotime.Time, base time.Duration, burst bool) protocol.ByteCount {
    current, maximum := c.receiveWindowSize,c.maxReceiveWindowSize
    if base <= 0 || base >= 2*time.Second { return maximum }
    elapsed := now.Sub(c.labStart)
    if c.labStart == 0 || elapsed <= 0 || elapsed > 4*base {
        c.labStart,c.labBytes,c.labLimit = now,c.bytesRead,current
        c.labLast,c.labPrev,c.labSeed = 0,0,0
    } else if elapsed >= base*3/4 || (burst && elapsed >= base/16) {
        consumed := min(c.bytesRead-c.labBytes, 8<<20)
        // 60% margin for refill delay and the 25% update threshold.
        c.labLimit = consumed*protocol.ByteCount(base)*8/(protocol.ByteCount(elapsed)*5)
        if burst {
            // Median of three intervals tolerates one stall or one compressed burst.
            sample := c.labLimit
            c.labLimit = max(min(c.labPrev,c.labLast),min(sample,max(c.labPrev,c.labLast)))
            c.labPrev,c.labLast = c.labLast,sample
        }
        c.labStart,c.labBytes = now,c.bytesRead
    }
    return min(maximum,max(current,c.labLimit))
}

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
import ("testing"; "time"; "github.com/apernet/quic-go/internal/monotime"; "github.com/apernet/quic-go/internal/protocol")
func TestMeasuredLimit(t *testing.T) {
    c:=streamFlowController{}
    c.receiveWindowSize=384<<10
    c.maxReceiveWindowSize=8<<20
    for _,row:=range []struct{ms,read,want int64}{
        {1,100000,393216},{51,350000,393216},{101,600000,800000},
        {201,700000,393216},{701,900000,393216},{801,9300000,8388608},
    } {
        c.bytesRead=protocol.ByteCount(row.read)
        got:=c.labMeasuredLimit(monotime.Time(row.ms*1000000),100*time.Millisecond,false)
        if int64(got)!=row.want {t.Fatal(row,got)}
    }
}
func TestConnectionHint(t *testing.T) {
    conn:=&connectionFlowController{}
    old:=streamFlowController{connection:conn,labLimit:1500000}
    old.bytesRead=5<<20
    old.labApplyHint(monotime.Time(time.Second),1500000)
    for _,row:=range []struct{sec int; last,want protocol.ByteCount; isolated bool}{
        {30,1600000,1500000,false},{36,420000,420000,false},{37,1600000,393216,false},
        {30,1600000,393216,true},{30,0,393216,false},{30,350000,393216,false},
    }{
        c:=streamFlowController{connection:conn,labLast:row.last}
        c.receiveWindowSize=384<<10
        if row.isolated {c.connection=&connectionFlowController{}}
        now:=monotime.Time(row.sec)*monotime.Time(time.Second)
        if got:=c.labApplyHint(now,393216);got!=row.want {t.Fatal(row,got)}
        c.bytesRead=2<<20
        if got:=c.labApplyHint(now,393216);got!=393216 {t.Fatal(got)}
    }
}
func TestBurstLimit(t *testing.T) {
    c:=streamFlowController{}
    c.receiveWindowSize=384<<10
    c.maxReceiveWindowSize=8<<20
    for _,row:=range []struct{ms,read,want int64}{
        {1,100000,393216},{11,200000,393216},{21,300000,1600000},
        {101,400000,1600000},{111,500000,1600000},{601,600000,393216},
        {605,700000,393216},{611,800000,393216},{651,900000,400000},
        {691,1000000,400000},
    } {
        c.bytesRead=protocol.ByteCount(row.read)
        got:=c.labMeasuredLimit(monotime.Time(row.ms*1000000),100*time.Millisecond,true)
        if int64(got)!=row.want {t.Fatal(row,got)}
    }
}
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
    subprocess.run(["gofmt","-w",root/name,conn,test],check=True)
    mod = tmp/"rtt.mod"
    shutil.copyfile(src/"go.mod",mod)
    shutil.copyfile(src/"go.sum",tmp/"rtt.sum")
    flag = "-modfile="+str(mod)
    subprocess.run(["go","mod","edit",flag,"-replace="+MODULE+"=../quic"],cwd=src,check=True)
    subprocess.run(["go","test",flag,"-mod=readonly","-race","-count=1","-v",MODULE],
                   cwd=src,env=dict(os.environ,GOWORK="off"),check=True)
    return flag
