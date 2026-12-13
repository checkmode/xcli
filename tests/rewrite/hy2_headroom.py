"""Isolated Bounded trial. Probe using existing flight headroom before raising the base."""

import subprocess

import build


def patch(tmp, tail=False, backoff=False):
    path = tmp / "brutal.go"
    s = build.replace(path.read_text(), "type boundedControl struct {", """type boundedControl struct {
    probing, low bool
    until, retry time.Duration""")
    s = build.replace(s, "if d.boost {", """if d.probing && d.sentAt < d.until {
        return min(limit, d.rate+d.rate/4)
    }
    if d.boost {""")
    s = build.replace(s, "previous := d.clean", """wasLow, tested := d.low, d.probing
    d.low, d.probing = false, false
    previous := d.clean""")
    s = build.replace(s, "d.rate = min(limit, d.rate+step)", """d.low = delivered >= d.rate*17/20
    if tested && delivered >= d.rate*11/10 {
        // Only confirmed delivery can justify extra flight above ordinary growth.
        // At the current minimum RTT, the extra window is at most 8 KiB.
        extra := congestion.ByteCount(8192*1e9*4/5) / congestion.ByteCount(base)
        step += min(extra, delivered-d.rate)
        println("XCLI trial headroom commit")
    }
    d.rate = min(limit, d.rate+step)
    if wasLow && d.low && now >= d.retry && d.rate < limit/2 {
        d.probing, d.until, d.retry = true, now+interval, now+3*interval
        println("XCLI trial headroom step")
    }""")
    if tail:
        s = build.replace(s, "probing, low bool", """probing, low bool
        cut time.Duration
        prefix congestion.ByteCount""")
        s = build.replace(s, "if elapsed < interval {", """if d.probing && elapsed >= base && d.cut == 0 {
            d.cut, d.prefix = now, d.delivered
        }
        if elapsed < interval {""")
        s = build.replace(s, "if tested && delivered >= d.rate*11/10 {", """evidence := delivered
        if tested && d.cut > 0 && now-d.cut >= base/2 && total-d.prefix >= 16*1024 {
            evidence = congestion.ByteCount(float64(total-d.prefix)/(now-d.cut).Seconds())
        }
        if tested && evidence >= d.rate*11/10 {""")
        s = build.replace(s, "min(extra, delivered-d.rate)", "min(extra, evidence-d.rate)")
        s = build.replace(s, "d.probing, d.until, d.retry =", """d.cut, d.prefix = 0, 0
        d.probing, d.until, d.retry =""")
    if backoff:
        s = build.replace(s, "probing, low bool", """probing, low bool
        failures uint""")
        s = build.replace(s, "wasLow, tested := d.low, d.probing", """wasLow, tested := d.low, d.probing
        if tested {
            d.failures = min(3, d.failures+1)
            d.retry = now + (2*interval << d.failures)
        }""")
        s = build.replace(s, "step += min(extra, evidence-d.rate)", """d.failures, d.retry = 0, now+2*interval
        step += min(extra, evidence-d.rate)""")
    path.write_text(s)
    tests = tmp / "bounded_test.go"
    tests.write_text(tests.read_text() + """
func TestHeadroom(t *testing.T) {
    const base = 40*time.Millisecond
    start := 10*time.Second
    ack := func(d *boundedControl, n int, size congestion.ByteCount, delay time.Duration) {
        d.observe(start+time.Duration(n)*80*time.Millisecond,base,base+delay,8000000,
            []congestion.AckedPacketInfo{{BytesAcked:size}})
    }
    for _, delay := range []time.Duration{0, 12*time.Millisecond} {
        d := &boundedControl{rate:2000000}
        ack(d,0,1200,0)
        ack(d,1,160000,2*time.Millisecond)
        if d.probing {t.Fatal("early probe")}
        ack(d,2,170000,2*time.Millisecond)
        rate := d.rate
        if !d.probing || rate!=2257812 || d.target(8000000)!=rate+rate/4 {
            t.Fatal("probe changed flight rate",d)
        }
        d.sentAt=d.until
        if d.target(8000000)!=rate {t.Fatal("expired pace")}
        ack(d,3,213000,delay)
        if d.probing {t.Fatal("cooldown")}
        if delay==0 && d.rate!=rate+rate/16+163840 {t.Fatal("flight bound",d)}
        if delay!=0 && d.rate>=rate {t.Fatal("queue protection",d)}
        ack(d,8,1200,0)
        if d.probing || d.low || d.retry!=0 {t.Fatal("idle reset")}
    }
}
""")
    if tail:
        tests.write_text(tests.read_text() + """
func TestTailSample(t *testing.T) {
    for _, high := range []bool{false,true} {
        d := &boundedControl{rate:2000000, probing:true, start:time.Second, last:time.Second}
        for i:=1; i<=2; i++ {
            size := congestion.ByteCount(70000)
            if (i==2)==high {size=100000}
            d.observe(time.Second+time.Duration(i)*40*time.Millisecond,40*time.Millisecond,
                42*time.Millisecond,8000000,[]congestion.AckedPacketInfo{{BytesAcked:size}})
        }
        if (d.rate>2125000)!=high {t.Fatal("wrong half",d)}
    }
}
""")
    if backoff:
        tests.write_text(tests.read_text() + """
func TestProbeBackoff(t *testing.T) {
    now:=time.Second
    d:=&boundedControl{rate:2000000, start:now, last:now}
    for i, want:=range []time.Duration{320,640,1280,1280,160} {
        d.probing,d.cut,d.prefix=true,0,0
        d.rate=2000000
        size:=congestion.ByteCount(160000)
        if i==4 {size=199000}
        now+=80*time.Millisecond
        d.observe(now,40*time.Millisecond,42*time.Millisecond,8000000,
            []congestion.AckedPacketInfo{{BytesAcked:size}})
        if d.retry-now!=want*time.Millisecond {t.Fatal("backoff",i,d)}
    }
    if d.failures!=0 {t.Fatal("stale failures")}
}
""")
    subprocess.run(["gofmt", "-w", path, tests], check=True)
