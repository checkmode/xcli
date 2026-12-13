"""Compare absolute queue-delay budgets with and without a flight reserve cap."""
import subprocess
import build


def patch(tmp, flight):
    path = tmp / "brutal.go"
    s = path.read_text()
    for anchor in ("rtt-base > ", "case delay > "):
        s = build.replace(s, anchor + "max(8*time.Millisecond, base/5)", anchor + "8*time.Millisecond")
    for divisor in (12, 24):
        s = build.replace(s, f", base/{divisor})", f", min(base,40*time.Millisecond)/{divisor})")
    if flight:
        for old, base, factor in [
            ("b.rttStats.MinRTT().Seconds() * 1.25", "b.rttStats.MinRTT()", 4),
            ("base.Seconds() * 1.25", "base", 4),
            ("base.Seconds()*1.125", "base", 8),
        ]:
            s = build.replace(s, old, f"({base}+min({base},40*time.Millisecond)/{factor}).Seconds()")
    path.write_text(s)
    test = tmp / "bounded_test.go"
    test.write_text(test.read_text() + """
type longPath struct {queuedRTT}
func (q longPath) MinRTT() time.Duration {return 100*time.Millisecond}
func TestDelayCeiling(t *testing.T) {
    t.Setenv("XCLI_HY2_PACING","bounded-port:443")
    b:=NewPortSender(10000000,false,443)
    for _, tc:=range []struct{ms time.Duration; want congestion.ByteCount}{
        {108, NORMAL}, {109,1000000},
    } {
        b.SetRTTStatsProvider(longPath{queuedRTT{smooth:tc.ms*time.Millisecond}})
        if n:=b.GetCongestionWindow(); n!=tc.want {t.Fatal(tc,n)}
    }
    d:=boundedControl{rate:5000000}
    for i:=1;i<=3;i++ {
        d.observe(time.Duration(i)*100*time.Millisecond,100*time.Millisecond,109*time.Millisecond,
            10000000,[]congestion.AckedPacketInfo{{BytesAcked:300000}})
    }
    if d.rate>=5000000 {t.Fatal("late pressure response")}
}
""".replace("NORMAL", "1050000" if flight else "1125000"))
    subprocess.run(["gofmt","-w",path,test],check=True)


def cadence(tmp, half):
    """Shorten the ACK observation window, preserving inactivity and boost budgets."""
    path = tmp / "brutal.go"
    body = path.read_text()
    # Only change the decision boundary. Retain the old interval for the
    # idle reset and accumulated pacing credit.
    duration = "base + base/2" if half else "base"
    body = build.replace(body, "if elapsed < interval {",
                         f"if elapsed < max(80*time.Millisecond, {duration}) {{")
    path.write_text(body)
    test = tmp / "bounded_test.go"
    test.write_text(test.read_text() + """
func TestDecisionInterval(t *testing.T) {
    for _, row := range []struct{base,expected time.Duration}{
        {20,80}, {40,80}, {100,DEADLINE}, {160,LONG},
    } {
        base:=row.base*time.Millisecond
        d:=boundedControl{rate:5000000}
        start:=time.Second
        at:=start+row.expected*time.Millisecond
        for _,stamp:=range []time.Duration{start,at-time.Nanosecond,at} {
            d.observe(stamp,base,base+9*time.Millisecond,10000000,
                []congestion.AckedPacketInfo{{BytesAcked:90000}})
            if (d.rate<5000000)!=(stamp==at) {t.Fatal(row,stamp,d.rate)}
        }
    }
}
""".replace("DEADLINE", "150" if half else "100").replace("LONG", "240" if half else "160"))
    subprocess.run(["gofmt", "-w", path, test], check=True)


def rebound(tmp):
    """One bounded increment on the first clean, fully used long-path window."""
    path = tmp / "brutal.go"
    body = build.replace(path.read_text(), "step := d.rate / 16", """step := d.rate / 16
        if !previous && d.clean && base >= 80*time.Millisecond && d.rate < limit/2 {
            // Require a complete decision window. Do not turn a delayed ACK
            // burst into a larger increment or jump above half the configured cap.
            if delivered <= d.rate*11/10 {
                step = max(step, min(d.rate/3, limit/2-d.rate))
            }
        }""")
    path.write_text(body)
    test = tmp / "bounded_test.go"
    test.write_text(test.read_text()+"""
func TestRebound(t *testing.T) {
    for _,tc:=range []struct {
        base, delay time.Duration
        rate, delivered, want congestion.ByteCount
        clean bool
    }{
        {100,0,1800000,1800000,2400000,false},
        {100,0,1800000,1800000,2250000,true},
        {100,0,1800000,2000000,1912500,false},
        {100,0,1800000,1500000,1912500,false},
        {100,2,1800000,1800000,1912500,false},
        {40,0,1800000,1800000,1912500,false},
        {160,0,2700000,2700000,3000000,false},
        {160,0,3000000,3000000,3187500,false},
    }{
        base:=tc.base*time.Millisecond
        d:=boundedControl{start:time.Second,last:time.Second,rate:tc.rate,clean:tc.clean}
        d.observe(time.Second+2*base,base,base+tc.delay*time.Millisecond,6000000,
            []congestion.AckedPacketInfo{{BytesAcked:tc.delivered*congestion.ByteCount(2*tc.base)/1000}})
        if d.rate!=tc.want {t.Fatal(tc,d.rate)}
    }
}
""")
    subprocess.run(["gofmt","-w",path,test],check=True)
