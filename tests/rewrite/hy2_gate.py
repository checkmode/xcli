"""Lab only: one known bottleneck, no endpoint inference or shared user data."""
import subprocess

import build


def patch(tmp):
    path = tmp / "brutal.go"
    s = build.replace(path.read_text(), "import (", 'import (\n "sync/atomic"')
    s = build.replace(s, "type boundedControl struct {", """type boundedControl struct {
        gate *growthGate""")
    s = build.replace(s, "return b\n}\n\nfunc NewInboundSender", """
    if b.bounded != nil { b.bounded.gate = &labQueue }
    return b
}

func NewInboundSender""")
    s = build.replace(s, "d.pressureAt = now", """if d.gate != nil { d.gate.pause(now,base) }
        d.pressureAt = now""")
    s = build.replace(s, "step := d.rampStep(now, base)", """next := *d
        step := next.rampStep(now, base)
        if step > 0 && d.gate != nil && !d.gate.claim(now,base) {
            fmt.Println("XCLI trial gate refused")
            step = 0
        } else {
            *d = next
        }""")
    s = build.replace(s, 'fmt.Println("XCLI trial limited step")', 'fmt.Println("XCLI trial gate step")')
    s += """
// The experiment creates one process per shared FIFO. Only extra growth
// uses this gate. Normal pacing, ACK handling and decreases are local.
type growthGate struct { until atomic.Int64 }
var labQueue growthGate

func (g *growthGate) pause(now,base time.Duration) {
    deadline := int64(now+base)
    for {
        old := g.until.Load()
        if old >= deadline || g.until.CompareAndSwap(old,deadline) { return }
    }
}
func (g *growthGate) claim(now,base time.Duration) bool {
    old := g.until.Load()
    return base > 0 && int64(now) >= old && g.until.CompareAndSwap(old,int64(now+base))
}
"""
    path.write_text(s)
    test = tmp / "bounded_test.go"
    test.write_text(test.read_text() + """
func TestGrowthGate(t *testing.T) {
    g := growthGate{}
    now, base := time.Second,40*time.Millisecond
    winners:=make(chan bool,32)
    for i:=0;i<32;i++ { go func(){winners<-g.claim(now,base)}() }
    n:=0
    for i:=0;i<32;i++ { if <-winners {n++} }
    if n!=1 {t.Fatal(n)}
    g.pause(now+base/2,base)
    g.pause(now,base)
    if g.claim(now+base,base) || !g.claim(now+base+base/2,base) {t.Fatal("expiry")}
    t.Setenv("XCLI_HY2_PACING","bounded-port:443")
    a,b:=NewPortSender(8000000,false,443),NewPortSender(8000000,false,444)
    if a.bounded.gate!=&labQueue || b.bounded!=nil { t.Fatal("scope") }
    d:=boundedControl{gate:&g,rate:2000000,start:now,last:now,pressureAt:now}
    for i:=1;i<=5;i++ {
        d.observe(now+time.Duration(i)*time.Millisecond*10,base,base+time.Millisecond,8000000,
            []congestion.AckedPacketInfo{{BytesAcked:20000}})
    }
    if d.rate!=2000000 || d.pressureAt!=now || d.retryAt!=0 { t.Fatal("refusal spent budget",d) }
    d.observe(now+time.Second,base,base,8000000,[]congestion.AckedPacketInfo{{BytesAcked:1200}})
    if d.gate!=&g || d.pressureAt!=0 { t.Fatal("idle reset",d) }
}
""")
    path.write_text(build.replace(s, "boundedControl{rate: d.rate, start: now, sentAt: d.sentAt}",
                                  "boundedControl{gate:d.gate,rate:d.rate,start:now,sentAt:d.sentAt}"))
    subprocess.run(["gofmt", "-w", path, test], check=True)
