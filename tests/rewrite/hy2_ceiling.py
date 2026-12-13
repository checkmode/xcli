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
