"""Restrict sustained growth to two ACK trains after observed queue pressure."""
import subprocess

import build


def patch(tmp):
    path = tmp / "brutal.go"
    body = build.replace(path.read_text(), "type boundedControl struct {", """type boundedControl struct {
        pressureAt, rampEnd, retryAt time.Duration
        remaining int""")
    body = build.replace(body, "d.rate = max(limit/10,", """d.pressureAt = now
        d.remaining = 0
        d.rate = max(limit/10,""")
    body = build.replace(body, "d.rate = min(limit*2/3, d.rate+d.rate/2)", """
        step := d.rampStep(now,base)
        if step > 0 {
            d.rate = min(limit*2/3, d.rate+step)""")
    body = build.replace(body, 'fmt.Println("XCLI trial sustained step")\n\t\t\t\treturn',
                         'fmt.Println("XCLI trial limited step")\n return\n }')
    body += """
func (d *boundedControl) rampStep(now, base time.Duration) congestion.ByteCount {
    if base <= 0 { return 0 }
    if d.remaining == 0 || now >= d.rampEnd {
        if d.pressureAt == 0 || now < d.pressureAt || now-d.pressureAt > 5*time.Second ||
            now < d.retryAt { return 0 }
        d.pressureAt = 0
        d.rampEnd = now + max(160*time.Millisecond,4*base)
        d.retryAt = now + max(1500*time.Millisecond,12*base)
        d.remaining = 2
    }
    d.remaining--
    // Limit the increase in rate times propagation RTT, even on long paths.
    return min(d.rate/2, congestion.ByteCount(48*1024*1e9)/congestion.ByteCount(base))
}
"""
    path.write_text(body)
    test = tmp / "bounded_test.go"
    source = build.replace(test.read_text(), "boundedControl{rate: tc.rate, start: time.Second, last: time.Second}",
                           "boundedControl{rate: tc.rate, start: time.Second, last: time.Second, pressureAt: time.Second}")
    source = build.replace(source, "3800000, 5333333", "3800000, 5028800")
    test.write_text(source + """
func TestLimited(t *testing.T) {
    now, base := 10*time.Second,40*time.Millisecond
    d := boundedControl{rate:2000000}
    if d.rampStep(now,base)!=0 {t.Fatal("no pressure")}
    d.pressureAt = now-6*time.Second
    if d.rampStep(now,base)!=0 {t.Fatal("stale pressure")}
    d.pressureAt = now-base
    if d.rampStep(now,base)!=1000000 || d.rampStep(now+base,base)!=1000000 ||
        d.rampStep(now+2*base,base)!=0 { t.Fatal("budget") }
    d.pressureAt = now+3*base
    if d.rampStep(now+time.Second,base)!=0 { t.Fatal("cooldown") }
    now+=1500*time.Millisecond
    if d.rampStep(now,100*time.Millisecond)!=491520 {t.Fatal("flight increment")}
    if d.rampStep(now+400*time.Millisecond,100*time.Millisecond)!=0 {t.Fatal("expired")}
    d = boundedControl{rate:2000000,start:now,last:now}
    d.observe(now+2*base,base,base+15*time.Millisecond,8000000,
        []congestion.AckedPacketInfo{{BytesAcked:150000}})
    if d.pressureAt!=now+2*base || d.rampStep(now+3*base,base)==0 {t.Fatal("unarmed")}
    d.observe(now+time.Second,base,base,8000000,
        []congestion.AckedPacketInfo{{BytesAcked:1200}})
    if d.remaining!=0 || d.pressureAt!=0 {t.Fatal("idle reset")}
}
""")
    subprocess.run(["gofmt", "-w", path, test], check=True)
