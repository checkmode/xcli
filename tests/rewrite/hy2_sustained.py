"""Lab-only Reserve ramp after a contiguous low-queue ACK train."""
import subprocess

import build


def patch(tmp):
    path = tmp / "brutal.go"
    body = build.replace(path.read_text(), "type boundedControl struct {", """type boundedControl struct {
        lowSince time.Duration
        lowBytes congestion.ByteCount""")
    body = build.replace(body, "d.last = now", """
    if d.rate >= limit/2 || smooth-base >= min(3*time.Millisecond, base/20) ||
        now-d.last > base/4 || now < d.last {
        d.lowSince, d.lowBytes = 0,0
    } else if d.lowSince == 0 {
        d.lowSince = now
    } else {
        for _, p := range packets { d.lowBytes += p.BytesAcked }
        if age := now-d.lowSince; age >= max(40*time.Millisecond,base) {
            bytes := d.lowBytes
            d.lowSince, d.lowBytes = 0,0
            if bytes >= 32*1024 && float64(bytes)/age.Seconds() >= float64(d.rate)*0.85 {
                d.rate = min(limit*2/3,d.rate+d.rate/2)
                d.clean,d.boost = false,false
                d.start,d.last,d.delivered = now,now,0
                fmt.Println("XCLI trial sustained step")
                return
            }
        }
    }
    d.last = now""")
    body = build.replace(body, "d.rate = min(limit, d.rate+step)", """
    d.rate = min(limit, d.rate+step)
    // A regular decision changed the reference rate. Restart byte accounting.
    d.lowSince, d.lowBytes = 0,0""")
    path.write_text(body)
    test = tmp / "bounded_test.go"
    test.write_text(test.read_text() + """
func TestSustained(t *testing.T) {
    for _, tc := range []struct {
        gap, high int
        bytes, rate, want congestion.ByteCount
    }{
        {0,0,17000,2000000,3000000},
        {0,0,16999,2000000,2000000},
        {0,2,20000,2000000,2000000},
        {2,0,20000,2000000,2000000},
        {0,0,40000,4000000,4000000},
        {0,0,40000,3800000,5333333},
    } {
        d := boundedControl{rate:tc.rate,start:time.Second,last:time.Second}
        now:=time.Second
        for i:=1;i<=5;i++ {
            now+=10*time.Millisecond
            if i==tc.gap {now+=time.Millisecond}
            smooth:=41*time.Millisecond
            if i==tc.high {smooth+=time.Millisecond}
            d.observe(now,40*time.Millisecond,smooth,8000000,
                []congestion.AckedPacketInfo{{BytesAcked:tc.bytes}})
        }
        if d.rate!=tc.want {t.Fatal(tc,d)}
    }
}
""")
    subprocess.run(["gofmt", "-w", path, test], check=True)
