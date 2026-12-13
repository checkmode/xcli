"""Lab-only early growth decision within Reserve's normal ACK observation window."""

import subprocess

import build


def patch(tmp):
    path = tmp / "brutal.go"
    body = build.replace(path.read_text(), "if elapsed < interval {", """
    if elapsed < interval {
        // Never change idle reset, loss accounting or the backoff interval.
        // Spend a partial window only on an immediate growth decision.
        if !d.clean || d.rate >= limit/2 || elapsed < max(base, 40*time.Millisecond) ||
            d.delivered < 32*1024 || smooth-base >= max(time.Millisecond, base/24) ||
            float64(d.delivered)/elapsed.Seconds() < float64(d.rate)*0.95 {
            return
        }
        fmt.Println("XCLI trial short ACK step")
    }
    if elapsed <= 0 {""")
    path.write_text(body)
    test = tmp / "bounded_test.go"
    test.write_text(test.read_text() + """
func TestShortAck(t *testing.T) {
    for _, tc := range []struct {
        ms int
        delay time.Duration
        n, rate congestion.ByteCount
        clean, grow bool
    }{
        {40,0,76000,2000000,true,true},
        {39,0,76000,2000000,true,false},
        {40,0,75999,2000000,true,false},
        {40,0,32000,800000,true,false},
        {40,2*time.Millisecond,80000,2000000,true,false},
        {40,0,80000,2000000,false,false},
        {40,0,160000,4000000,true,false},
    } {
        d := boundedControl{start:time.Second,last:time.Second,rate:tc.rate,clean:tc.clean}
        base := 40*time.Millisecond
        d.observe(time.Second+time.Duration(tc.ms)*time.Millisecond,base,base+tc.delay,8000000,
            []congestion.AckedPacketInfo{{BytesAcked:tc.n}})
        if tc.grow {
            if d.rate != tc.rate*5/4 || d.delivered != 0 { t.Fatal(tc,d) }
        } else if d.rate != tc.rate || d.delivered != tc.n || d.start!=time.Second {t.Fatal(tc,d)}
    }
    d := boundedControl{start:time.Second,last:time.Second,rate:2000000,clean:true}
    for i:=1;i<=2;i++ {
        d.observe(time.Second+time.Duration(i)*40*time.Millisecond,40*time.Millisecond,55*time.Millisecond,
            8000000,[]congestion.AckedPacketInfo{{BytesAcked:80000}})
    }
    if d.rate!=1840000 || d.clean { t.Fatal("backoff",d) }
}
""")
    subprocess.run(["gofmt", "-w", path, test], check=True)
