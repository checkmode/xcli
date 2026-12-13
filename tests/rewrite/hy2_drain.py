"""Lab overlay to retract spare flight capacity at high rates when RTT rises."""

import subprocess

import build


def patch(tmp, proactive=False):
    path = tmp / "brutal.go"
    anchor = "if cwnd < b.maxDatagramSize"
    body = """
    if b.bounded != nil && b.bounded.rate >= b.bps/3 {
        base := b.rttStats.MinRTT()
        if base > 0 && rtt-base > max(8*time.Millisecond,base/5) {
            cwnd = congestion.ByteCount(float64(b.bounded.rate)*base.Seconds())
        }
    }
    """
    if proactive:
        body = build.replace(body, "if base > 0 &&", """if base > 0 && b.bounded.rate >= b.bps/2 {
            // Keep the cap continuous and monotone across the threshold.
            floor := float64(b.bps/2)*base.Seconds()*1.25
            cwnd = congestion.ByteCount(max(floor, float64(b.bounded.rate)*base.Seconds()*1.125))
        }
        if base > 0 &&""")
    path.write_text(build.replace(path.read_text(), anchor, body + anchor))
    test = tmp / "bounded_test.go"
    test.write_text(test.read_text() + """
func TestDrain(t *testing.T) {
    t.Setenv("XCLI_HY2_PACING", "bounded-port:443")
    b := NewPortSender(9000000, false, 443)
    for _, tc := range []struct {rtt time.Duration; rate, want congestion.ByteCount}{
        {48,4000000,200000}, {49,4000000,160000}, {49,3000000,120000},
        {49,2000000,100000}, {40,4000000,200000},
    } {
        b.SetRTTStatsProvider(queuedRTT{smooth:tc.rtt*time.Millisecond})
        b.bounded.rate = tc.rate
        if n:=b.GetCongestionWindow(); n!=tc.want {t.Fatal(tc,n)}
        if b.bounded.target(b.bps)!=tc.rate {t.Fatal("changed pacing rate")}
    }
}
""")
    if proactive:
        test.write_text(test.read_text() + """
func TestReserve(t *testing.T) {
    t.Setenv("XCLI_HY2_PACING", "bounded-port:443")
    b := NewPortSender(10000000, false, 443)
    for _, tc := range []struct {rtt time.Duration; rate, want congestion.ByteCount}{
        {40,4900000,245000}, {40,5000000,250000}, {40,5100000,250000}, {48,6000000,270000},
        {49,6000000,240000}, {40,6000000,270000},
    } {
        b.SetRTTStatsProvider(queuedRTT{smooth:tc.rtt*time.Millisecond})
        b.bounded.rate = tc.rate
        if n:=b.GetCongestionWindow(); n!=tc.want {t.Fatal(tc,n)}
    }
}
""")
    subprocess.run(["gofmt", "-w", path, test], check=True)
