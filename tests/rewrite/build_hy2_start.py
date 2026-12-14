"""Isolated HY2 experiment. Run BBR measurements under a bounded initial pacing policy."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from build_hy2_fair import build


def patch(src,tmp):
    base=src/build.HY
    sender=base/"congestion/bbr/bbr_sender.go"
    util=base/"congestion/utils.go"
    hub=base/"hub.go"
    for p in (sender,util,hub): p.parent.chmod(0o700)
    text=build.replace(sender.read_text(),"type bbrSender struct {","""type bbrSender struct {
        startLimit congestion.ByteCount
        startDone bool""")
    text=build.replace(text,"func (b *bbrSender) bandwidthForPacer() congestion.ByteCount {",
        """func (b *bbrSender) bandwidthForPacer() congestion.ByteCount {
            if b.startLimit==0 {return b.normalRate()}
            if !b.startDone {return b.startLimit}
            return min(b.startLimit,b.normalRate())
        }
        func (b *bbrSender) normalRate() congestion.ByteCount {""")
    text=build.replace(text,"func (b *bbrSender) GetCongestionWindow() congestion.ByteCount {",
        """func (b *bbrSender) GetCongestionWindow() congestion.ByteCount {
            if b.startLimit>0 && !b.startDone {
                budget:=congestion.ByteCount(float64(b.startLimit)*min(b.getMinRtt(),250*time.Millisecond).Seconds()*1.25)
                return max(4*b.maxDatagramSize,min(budget,b.maxCongestionWindow))
            }""")
    text=build.replace(text,"totalBytesAckedBefore := b.sampler.TotalBytesAcked()", """
        if b.startLimit>0 && !b.startDone {
            b.checkQueue(b.rttStats.MinRTT(), b.rttStats.SmoothedRTT(),len(lostPackets))
        }
        totalBytesAckedBefore := b.sampler.TotalBytesAcked()""")
    text+="""
// Set once before handing the controller to the connection.
func (b *bbrSender) StartAt(rate uint64) {
    if rate>=125000 && rate<=125000000 { b.startLimit=congestion.ByteCount(rate) }
}
func (b *bbrSender) checkQueue(base,smooth time.Duration,lost int) {
    if lost>=4 || (base>0 && smooth-base>max(12*time.Millisecond,base/4)) {b.startDone=true}
}
"""
    sender.write_text(text)
    util.write_text(util.read_text()+"""
func StartBounded(conn *quic.Conn,tx uint64) {
    b:=bbr.NewBbrSender(bbr.DefaultClock{},seedPacketSize(conn.InitialPacketSize(),bbr.GetInitialPacketSize(conn.RemoteAddr())),bbr.ProfileStandard)
    b.StartAt(tx)
    conn.SetCongestionControl(b)
}
""")
    hub.write_text(build.replace(hub.read_text(),
        "congestion.UseBrutal(conn, quicParams.BrutalUp, quicParams.BrutalDisableLossCompensation)",
        "congestion.StartBounded(conn,quicParams.BrutalUp)"))
    test=sender.with_name("start_trial_test.go")
    test.write_text("""package bbr
import ("testing";"time")
func TestBoundedStart(t *testing.T){
    b:=NewBbrSender(DefaultClock{},1200,ProfileStandard)
    b.StartAt(7500000)
    b.minRtt=100*time.Millisecond
    if b.bandwidthForPacer()!=7500000 || b.GetCongestionWindow()!=937500 {t.Fatal("bad opening")}
    b.checkQueue(b.minRtt,125*time.Millisecond,1)
    if b.startDone {t.Fatal("premature")}
    b.checkQueue(b.minRtt,126*time.Millisecond,0)
    b.checkQueue(b.minRtt,b.minRtt,0)
    if !b.startDone || b.bandwidthForPacer()>7500000 {t.Fatal("queue")}
    c:=NewBbrSender(DefaultClock{},1200,ProfileStandard)
    c.StartAt(7500000)
    c.checkQueue(0,0,4)
    if !c.startDone {t.Fatal("loss")}
}
""")
    subprocess.run(["gofmt","-w",sender,test,util,hub],check=True)
    subprocess.run(["go","test","-race","-mod=readonly","-count=1","./transport/internet/hysteria/congestion/..."],cwd=src,check=True)


def pair(source,out,arch,modify=patch):
    build.verify(source)
    out.mkdir()
    env=dict(os.environ,GOOS="linux",GOARCH=arch,GOARM64="v8.0",GOAMD64="v1",CGO_ENABLED="0")
    if subprocess.check_output(["go","env","GOVERSION"],text=True).strip()!="go1.27.5":
        raise ValueError("unexpected Go toolchain")
    with tempfile.TemporaryDirectory() as temp:
        tmp=Path(temp).resolve()
        src=Path(shutil.copytree(source,tmp/"core",copy_function=shutil.copyfile))
        build.verify(src)
        for name in ("stock","candidate"):
            if name=="candidate":
                modify(src,tmp)
            dst=(out/name).resolve()
            subprocess.run(["go","build","-mod=readonly","-trimpath","-buildvcs=false",
                            "-o",dst,"./main"],env=env,cwd=src,check=True)
            print(name,hashlib.sha256(dst.read_bytes()).hexdigest())


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--arch",choices=("amd64","arm64"),required=True)
    pair(**vars(parser.parse_args()))
