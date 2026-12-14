"""Probe for restored delivery capacity only when RTT has returned near its floor."""
import argparse
from pathlib import Path
import subprocess
from build_hy2_window import build, start, patch as window


def patch(src,tmp):
    window(src,tmp)
    p=src/build.HY/"congestion/bbr/bbr_sender.go"
    s=build.replace(p.read_text(),"type bbrSender struct {","""type bbrSender struct {
        probeEarly bool
        probeCount int""")
    s=build.replace(s,"b.refreshEnd = b.roundTripCount + 8","""b.refreshEnd = b.roundTripCount + 8
        b.probeEarly=os.Getenv("XCLI_PROBE_EARLY")=="1" """)
    anchor="b.cycleCurrentOffset = (b.cycleCurrentOffset + 1) % gainCycleLength"
    s=build.replace(s,anchor,'''if b.probeEarly && b.readyForProbe(b.rttStats.MinRTT(),b.rttStats.SmoothedRTT(),hasLosses,priorInFlight) {
        b.cycleCurrentOffset=0
        b.probeCount++
        fmt.Fprintf(os.Stderr,"PROBE %d %d %d %d\\n",b.trialID,b.probeCount,b.roundTripCount,time.Now().UnixMicro())
    }else{'''+anchor+"}")
    s+="""
func (b *bbrSender) readyForProbe(base,smooth time.Duration,loss bool,flight congestion.ByteCount) bool {
    if b.cycleCurrentOffset<2 || loss || base<=0 || smooth<=0 || b.probeCount>=6 ||
        b.roundTripCount>=b.refreshEnd+24 || b.roundTripCount<b.refreshEnd {return false}
    return smooth-base<=base/16 && flight>=b.getTargetCongestionWindow(0.5)
}
"""
    p.write_text(s)
    test=p.with_name("probe_trial_test.go")
    test.write_text("""package bbr
import ("testing";"time")
func TestEarlyProbe(t *testing.T){
    b:=NewBbrSender(DefaultClock{},1200,ProfileStandard)
    ms:=time.Millisecond
    b.minRtt=100*ms
    b.refreshEnd=8
    b.cycleCurrentOffset=2
    b.roundTripCount=8
    allowed:=func()bool{return b.readyForProbe(100*ms,105*ms,false,10000000)}
    if !allowed() || b.readyForProbe(100*ms,109*ms,false,10000000) ||
       b.readyForProbe(100*ms,105*ms,true,10000000) ||
       b.readyForProbe(100*ms,105*ms,false,0) {t.Fatal("bounds")}
    b.roundTripCount=7
    if allowed(){t.Fatal("during short window")}
    b.roundTripCount=32
    if allowed(){t.Fatal("expired")}
    b.roundTripCount=10
    b.probeCount=6
    if allowed(){t.Fatal("budget")}
    b.probeCount=0
    b.cycleCurrentOffset=1
    if allowed(){t.Fatal("drain")}
}
""")
    subprocess.run(["gofmt","-w",p,test],check=True)
    subprocess.run(["go","test","-race","-mod=readonly","-count=1","./transport/internet/hysteria/congestion/..."],cwd=src,check=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--arch",choices=("amd64","arm64"),required=True)
    start.pair(**vars(parser.parse_args()),modify=patch)
