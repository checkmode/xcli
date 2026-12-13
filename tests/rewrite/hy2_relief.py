"""Offline-only growth from sustained delivery above the last queued sample."""

import subprocess

import build


def patch(tmp, dual=False, guarded=False):
    path = tmp / "brutal.go"
    s = build.replace(path.read_text(), "import (", 'import (\n "golang.org/x/sys/unix"')
    s = build.replace(s, "type boundedControl struct {", """type boundedControl struct {
    queued congestion.ByteCount
    pressure time.Duration
    increases int""")
    s = build.replace(s, "d.rate = max(limit/10,", """if delivered >= limit/10 && delivered >= d.rate*7/10 {
        d.queued, d.pressure, d.increases = delivered, now, 0
    }
    d.rate = max(limit/10,""")
    s = build.replace(s, "d.rate = min(limit, d.rate+step)", r"""if d.queued > 0 && now-d.pressure <= 16*interval && d.increases < 3 &&
        delivered > d.queued+d.queued/16 && delivered >= d.rate*17/20 && d.rate < limit/2 {
        // Use existing acknowledgements. No separate bandwidth probe.
        extra := congestion.ByteCount(16384*1e9*4/5) / congestion.ByteCount(base)
        if bump := min(extra, d.rate/3-step); bump > 0 {
            step += bump
            d.increases++
            var ts unix.Timespec
            if err := unix.ClockGettime(unix.CLOCK_MONOTONIC, &ts); err != nil { panic(err) }
            fmt.Printf("LAB_RELIEF %d %d %d %d %d %d %d %d\n", ts.Nano(), base, delay, d.queued, delivered, d.rate, step, bump)
        }
    }
    d.rate = min(limit, d.rate+step)""")
    if dual:
        s = build.replace(s, "queued congestion.ByteCount", "queued, prior congestion.ByteCount")
        anchor = "d.queued, d.pressure, d.increases = delivered, now, 0"
        s = build.replace(s, anchor, """d.prior = delivered
        if now-d.pressure <= 10*interval {
            d.prior = d.queued
        }
        """ + anchor)
        s = build.replace(s, "if d.queued > 0", """reference := max(d.prior, d.queued)
        if d.queued > 0""")
        s = build.replace(s, "d.queued+d.queued/16", "reference+reference/16")
        s = build.replace(s, "delay, d.queued, delivered", "delay, reference, delivered")
    if guarded:
        s = build.replace(s, "d.queued, d.pressure, d.increases = delivered, now, 0",
            """reference := max(delivered, min(d.rate, delivered+delivered/4))
            d.queued, d.pressure, d.increases = reference, now, 0""")
    path.write_text(s)
    tests = tmp / "bounded_test.go"
    tests.write_text(tests.read_text() + """
func TestRelief(t *testing.T) {
    now := time.Second
    d := &boundedControl{start:now,last:now,rate:2100000}
    ack := func(amount congestion.ByteCount, delay time.Duration) {
        now+=80*time.Millisecond
        d.observe(now,40*time.Millisecond,40*time.Millisecond+delay,8000000,
            []congestion.AckedPacketInfo{{BytesAcked:amount}})
    }
    ack(160000,12*time.Millisecond)
    if d.queued!=2000000 || d.increases!=0 {t.Fatal("pressure",d)}
    ack(170000,2*time.Millisecond)
    if d.increases!=0 {t.Fatal("threshold equality",d)}
    d.rate=2000000
    for i:=1;i<=4;i++ {
        old:=d.rate
        ack(old*8/100+12000,2*time.Millisecond)
        if d.increases!=min(i,3) || d.rate>old+old/16+327680 {t.Fatal("growth cap",i,d)}
    }
    d.rate,d.increases,d.pressure=2000000,0,now-2*time.Second
    ack(190000,2*time.Millisecond)
    if d.increases!=0 {t.Fatal("stale pressure")}
    now+=time.Second
    ack(190000,0)
    if d.queued!=0 {t.Fatal("idle reset")}
}
""")
    if guarded:
        tests.write_text(build.replace(tests.read_text(), "rate:2100000", "rate:2000000") + """
func TestGuarded(t *testing.T) {
    d:=&boundedControl{rate:2700000,start:time.Second,last:time.Second}
    ack:=func(n int,size congestion.ByteCount,delay time.Duration) {
        d.observe(time.Second+time.Duration(n)*80*time.Millisecond,40*time.Millisecond,
            40*time.Millisecond+delay,8000000,[]congestion.AckedPacketInfo{{BytesAcked:size}})
    }
    ack(1,160000,12*time.Millisecond)
    if d.queued!=2500000 {t.Fatal("reference cap",d)}
    ack(2,186000,2*time.Millisecond)
    if d.increases!=0 {t.Fatal("unconfirmed increase",d)}
    ack(3,220000,2*time.Millisecond)
    if d.increases!=1 {t.Fatal("missed recovery",d)}
}
""")
    if dual:
        tests.write_text(tests.read_text() + """
func TestTwoSamples(t *testing.T) {
    d:=&boundedControl{rate:2000000, start:time.Second, last:time.Second}
    for i, n:=range []congestion.ByteCount{160000,140000,155000,180000} {
        delay:=2*time.Millisecond
        if i<2 {delay=12*time.Millisecond}
        d.observe(time.Second+time.Duration(i+1)*80*time.Millisecond,40*time.Millisecond,
            40*time.Millisecond+delay,8000000,[]congestion.AckedPacketInfo{{BytesAcked:n}})
        if (d.increases!=0)!=(i==3) {t.Fatal("two sample gate",i,d)}
    }
}
""")
    subprocess.run(["gofmt", "-w", path, tests], check=True)
