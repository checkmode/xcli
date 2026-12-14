"""A/B the lifetime of bandwidth samples only after the guarded handoff."""
import argparse
from pathlib import Path
import subprocess

from build_hy2_switch import start, build, instrument


def patch(src,tmp):
    instrument(src,tmp,True)
    p=src/build.HY/"congestion/bbr/bbr_sender.go"
    s=build.replace(p.read_text(),"type bbrSender struct {","""type bbrSender struct {
        refreshEnd roundTripCount
        shortened bool""")
    s=build.replace(s,"b.startDone = true","""b.startDone = true
        b.refreshWindow(os.Getenv("XCLI_SHORT_WINDOW")=="1")
        if b.trialID>0 {
            fmt.Fprintf(os.Stderr,"WIN %d %t %d\\n",b.trialID,b.shortened,b.roundTripCount)
        }""")
    s=build.replace(s,"b.roundTripCount++","b.roundTripCount++\n b.expireWindow()")
    s+="""
func (b *bbrSender) refreshWindow(short bool) {
    if !short {return}
    b.shortened=true
    b.maxBandwidth.SetWindowLength(2)
    b.refreshEnd=b.roundTripCount+8
}
func (b *bbrSender) expireWindow() {
    if b.shortened && b.roundTripCount>=b.refreshEnd {
        b.maxBandwidth.SetWindowLength(roundTripCount(bandwidthWindowSize))
        b.shortened=false
    }
}
"""
    p.write_text(s)
    test=p.with_name("refresh_trial_test.go")
    test.write_text("""package bbr
import "testing"
func TestRefreshWindow(t *testing.T){
    b:=NewBbrSender(DefaultClock{},1200,ProfileStandard)
    b.roundTripCount=5
    b.maxBandwidth.Reset(100,5)
    b.refreshWindow(false)
    if b.maxBandwidth.windowLength!=roundTripCount(bandwidthWindowSize) {t.Fatal("disabled")}
    b.refreshWindow(true)
    for i:=roundTripCount(6);i<=13;i++ {
        b.roundTripCount=i
        b.expireWindow()
        b.maxBandwidth.Update(20,i)
        if b.shortened!=(i<13) {t.Fatal("duration")}
        if i==8 && b.maxBandwidth.GetBest()!=20 {t.Fatal("stale")}
    }
    if b.maxBandwidth.windowLength!=roundTripCount(bandwidthWindowSize) {t.Fatal("restore")}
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
