"""Trace and compare immediate vs persistent queue detection on the same trial binary."""
import argparse
from pathlib import Path
import subprocess
import build_hy2_start as start
from build_hy2_fair import build


def instrument(src,tmp,guard=False):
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
    if guard:
        s=build.replace(s,"trialID uint64","trialID uint64\n    sentTrial congestion.ByteCount\n    firstLoss time.Duration")
        s=build.replace(s,"b.pacer.SentPacket(sentTime, bytes)", """if b.startLimit>0 && !b.startDone && isRetransmittable && b.sentTrial<32768 {
            b.sentTrial+=bytes
        }
        b.pacer.SentPacket(sentTime, bytes)""")
        s=build.replace(s,"done:=lost>=4 || !b.confirm || age-b.above>=min(base/8,15*time.Millisecond)","""
        done:=true
        if b.confirm {
            if lost>=4 && (b.firstLoss==0 || age-b.firstLoss>max(base,50*time.Millisecond)) {
                b.firstLoss=age
            }
            repeated:=lost>=4 && age-b.firstLoss>=10*time.Millisecond
            done=repeated || (b.sentTrial>=32768 && queue && age-b.above>=min(base/8,15*time.Millisecond))
        }""")
        s=build.replace(s,"open 0 0 0 0","open %d 0 0 0")
        s=build.replace(s,"b.trialID,b.confirm)","b.trialID,b.confirm,b.opened.UnixMicro())")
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
    if guard:
        test.write_text("""package bbr
import ("testing";"time")
func TestGuard(t *testing.T){
    ms:=time.Millisecond
    b:=&bbrSender{confirm:true}
    if b.observe(ms,100*ms,140*ms,0) || b.observe(20*ms,100*ms,140*ms,0) {t.Fatal("warmup")}
    b.sentTrial=32768
    if b.observe(21*ms,100*ms,105*ms,0)||b.observe(22*ms,100*ms,140*ms,0)||!b.observe(35*ms,100*ms,140*ms,0){t.Fatal("queue")}
    c:=&bbrSender{confirm:true}
    if c.observe(ms,100*ms,110*ms,10)||c.observe(3*ms,100*ms,110*ms,5)||c.observe(110*ms,100*ms,110*ms,5)||!c.observe(121*ms,100*ms,110*ms,4){t.Fatal("recurrence")}
}
""")
        prior=p.with_name("start_trial_test.go")
        prior.write_text(build.replace(prior.read_text(),"func TestBoundedStart(t *testing.T) {",
            'func TestBoundedStart(t *testing.T) {\n t.Setenv("XCLI_TRIAL_CONFIRM","0")'))
    subprocess.run(["gofmt","-w",p,test],check=True)
    subprocess.run(["go","test","-race","-mod=readonly","-count=1","./transport/internet/hysteria/congestion/..."],cwd=src,check=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--arch",choices=("amd64","arm64"),required=True)
    parser.add_argument("--guard",action="store_true")
    args=vars(parser.parse_args())
    guard=args.pop("guard")
    start.pair(**args,modify=lambda src,tmp:instrument(src,tmp,guard))
