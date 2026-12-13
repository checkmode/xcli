"""Test-only Bounded recovery based on observed delivery, without a capacity schedule."""

import subprocess
import build


def patch(tmp, confirm=False):
    sender = tmp / "brutal.go"
    s = build.replace(
        sender.read_text(),
        "type boundedControl struct {",
        """type boundedControl struct {
    recent congestion.ByteCount
    measured, retry time.Duration
    ready bool""",
    )
    s = build.replace(
        s,
        "previous := d.clean",
        """armed := d.ready
    d.ready = false
    previous := d.clean""",
    )
    s = build.replace(
        s,
        "delay := smooth - base",
        """delay := smooth - base
    // Expire unconfirmed capacity. A reset on idle also forgets this state.
    if now-d.measured > 8*time.Second || min(delivered,d.rate) >= d.recent {
        d.recent, d.measured = min(delivered,d.rate), now
    }""",
    )
    s = build.replace(
        s,
        "d.rate = min(limit, d.rate+step)",
        """d.ready = delivered >= d.rate*9/10
    if armed && d.ready && now >= d.retry && d.recent > d.rate*3/2 {
        step = max(step, min(d.rate*3/4, d.recent*9/10-d.rate))
        println("XCLI trial recall step")
        d.retry = now + max(time.Second, 6*interval)
    }
    d.rate = min(limit, d.rate+step)""",
    )
    if confirm:
        s = build.replace(s, "recent congestion.ByteCount", "recent, limited congestion.ByteCount")
        s = build.replace(
            s,
            "delay := smooth - base",
            """delay := smooth - base
        if delay > max(8*time.Millisecond,base/5) {
            d.limited = delivered
        }""",
        )
        s = build.replace(
            s,
            "if armed && d.ready",
            """if d.limited > 0 && delivered > d.limited+d.limited/16 &&
            armed && d.ready""",
        )
    sender.write_text(s)
    tests = tmp / "bounded_test.go"
    tests.write_text(tests.read_text() + """
func TestRecall(t *testing.T) {
    const base = 40*time.Millisecond
    start := 10*time.Second
    ack := func(d *boundedControl, n int, size congestion.ByteCount, delay time.Duration) {
        d.observe(start+time.Duration(n)*80*time.Millisecond,base,base+delay,8000000,
            []congestion.AckedPacketInfo{{BytesAcked:size}})
    }
    d:= &boundedControl{rate:5000000}
    ack(d,0,1200,0)
    ack(d,1,400000,12*time.Millisecond)
    if d.recent!=5000000 || d.rate>=5000000 { t.Fatal("did not retain prior delivery",d) }
    d.rate=2000000
    ack(d,2,160000,2*time.Millisecond)
    if d.rate!=2125000 || d.retry!=0 {t.Fatal("early jump",d)}
    ack(d,3,170000,2*time.Millisecond)
    if d.rate!=3718750 || d.retry<=d.last {t.Fatal("no probe",d)}
    d.rate=2000000
    ack(d,4,160000,2*time.Millisecond)
    if d.rate!=2125000 {t.Fatal("missing cooldown",d)}
    ack(d,5,170000,15*time.Millisecond)
    if d.ready || d.rate>=2125000 {t.Fatal("queue protection",d)}
    ack(d,12,1200,0)
    if d.recent!=0 || d.ready || d.retry!=0 {t.Fatal("idle state retained",d)}
    d.rate=2000000
    d.recent,d.measured,d.ready=5000000,d.last-9*time.Second,true
    ack(d,13,160000,2*time.Millisecond)
    if d.recent!=2000000 || d.retry!=0 {t.Fatal("stale capacity",d)}
}
""")
    if confirm:
        tests.write_text(
            build.replace(
                tests.read_text(),
                "d.rate=2000000\n    ack(d,2,",
                """d.rate=2000000
    // High historical delivery by itself must not re-arm the probe.
    gated:=*d
    ack(&gated,2,160000,2*time.Millisecond)
    ack(&gated,3,170000,2*time.Millisecond)
    if gated.retry!=0 {t.Fatal("unconfirmed growth",gated)}
    d.limited=1900000
    ack(d,2,""",
            )
        )
    subprocess.run(["gofmt", "-w", sender, tests], check=True)
