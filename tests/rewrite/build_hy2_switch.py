"""Trace and compare immediate vs persistent queue detection on the same trial binary."""
import argparse
from pathlib import Path
import subprocess
import build_hy2_start as start
from build_hy2_fair import build


def instrument(src,tmp):
    start.patch(src,tmp)
    p=src/build.HY/"congestion/bbr/bbr_sender.go"
    s=build.replace(p.read_text(),'import (','import (\n "sync/atomic"')
    s=build.replace(s,"type bbrSender struct {","""var serial atomic.Uint64
type bbrSender struct {
    trialID uint64
    confirm bool
    opened time.Time
    above time.Duration
    reported bool""")
    s=build.replace(s,'b.startLimit = congestion.ByteCount(rate)','''b.startLimit = congestion.ByteCount(rate)
        b.confirm=os.Getenv("XCLI_TRIAL_CONFIRM")=="1"
        b.trialID=serial.Add(1)
        b.opened=time.Now()
        fmt.Fprintf(os.Stderr,"LAB %d %t open 0 0 0 0\\n",b.trialID,b.confirm)''')
    s=build.replace(s,'if lost >= 4 || (base > 0 && smooth-base > max(12*time.Millisecond, base/4)) {','''if b.observe(time.Since(b.opened),base,smooth,lost) {''')
    s+="""
func (b *bbrSender) observe(age,base,smooth time.Duration,lost int) bool {
    queue:=base>0 && smooth-base>max(12*time.Millisecond,base/4)
    if !queue {b.above=0}
    if !queue && lost<4 {return false}
    if queue && b.above==0 {b.above=age}
    done:=lost>=4 || !b.confirm || age-b.above>=min(base/8,15*time.Millisecond)
    if done || !b.reported {
        event:="pending"
        if done {event="switch"}
        fmt.Fprintf(os.Stderr,"LAB %d %t %s %d %d %d %d\\n",b.trialID,b.confirm,event,age.Microseconds(),base.Microseconds(),smooth.Microseconds(),lost)
        b.reported=true
    }
    return done
}
"""
    p.write_text(s)
    test=p.with_name("switch_trial_test.go")
    test.write_text("""package bbr
import ("testing";"time")
func TestConfirmation(t *testing.T){
    b:=&bbrSender{confirm:true}
    ms:=time.Millisecond
    sample:=func(at,delta int)bool{return b.observe(time.Duration(at)*ms,100*ms,time.Duration(100+delta)*ms,0)}
    if sample(1,26)||sample(12,28)||sample(13,20)||sample(14,40)||sample(26,40)||!sample(27,40){t.Fatal("persistence")}
    if !b.observe(30*ms,100*ms,100*ms,4) {t.Fatal("loss")}
}
""")
    subprocess.run(["gofmt","-w",p,test],check=True)
    subprocess.run(["go","test","-race","-mod=readonly","-count=1","./transport/internet/hysteria/congestion/..."],cwd=src,check=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--arch",choices=("amd64","arm64"),required=True)
    start.pair(**vars(parser.parse_args()),modify=instrument)
