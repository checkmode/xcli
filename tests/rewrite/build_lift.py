"""Lab only. Raise the recovery cap only after confirmed premium delivery."""
import argparse
import json
import subprocess
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"rewrite/core"))
import build


def experiment(source, output, *, caps=False):
    root = build.ROOT
    s = (root/"bounded.go.inc").read_text()
    change = build.replace
    s = change(s, "clean, boost bool", "clean, boost, lift, fast bool")
    s = change(s, 'if os.Getenv("XCLI_HY2_PACING") == "bounded"', """mode := os.Getenv("XCLI_HY2_PACING")
    if (mode == "bounded" || mode == "lift")""")
    s = change(s, "{rate:b.bps}", '{rate:b.bps, lift:mode=="lift"}')
    s = change(s, "{rate:d.rate,", "{lift:d.lift, rate:d.rate,")
    s = change(s, "if d.boost {", """if d.fast && d.boost { return limit+limit*2/5 }
    if d.boost {""")
    s = change(s, "previous := d.clean", """premium := d.boost
    d.fast = false
    previous := d.clean""")
    s = change(s, "d.bank >= interval/4", """d.bank >= interval/4
        d.fast = d.lift && premium && d.boost && delivered >= limit*115/100 && d.bank >= interval/2""")
    tests = (root/"bounded_test.go.inc").read_text()+"""
func TestLift(t *testing.T) {
    t.Setenv("XCLI_HY2_PACING","lift")
    d:=NewInboundSender(1000000,false).bounded
    if d==nil || !d.lift || NewInboundSender(1000000,true).bounded!=nil {t.Fatal("mode")}
    ack:=func(ms int, n congestion.ByteCount, delay int) {
        d.observe(time.Second+time.Duration(ms)*time.Millisecond,40*time.Millisecond,
            time.Duration(40+delay)*time.Millisecond,1000000,[]congestion.AckedPacketInfo{{BytesAcked:n}})
    }
    ack(0,1000,0)
    d.bank=time.Second
    ack(80,80000,0)
    ack(160,80000,0)
    if d.target(1000000)!=1250000 {t.Fatal("premature lift")}
    ack(240,95000,0)
    if d.target(1000000)!=1400000 {t.Fatal("missing lift")}
    ack(320,80000,0)
    if d.target(1000000)!=1250000 {t.Fatal("missing fallback")}
    ack(400,95000,0)
    ack(480,95000,15)
    if d.target(1000000)>=1000000 || d.fast {t.Fatal("delay")}
    ack(1100,95000,0)
    if !d.lift || d.fast || d.bank!=0 {t.Fatal("idle")}
}
"""
    if caps:
        s = change(s, "lift, fast bool", "lift, fast, narrow, marked bool")
        s = change(s, '|| mode == "lift"', '|| mode == "lift" || mode == "lift125"')
        s = change(s, 'lift:mode=="lift"', 'lift:mode!="bounded", narrow:mode=="lift125"')
        s = change(s, "lift:d.lift,", "lift:d.lift, narrow:d.narrow, marked:d.marked,")
        s += """
func (d *boundedControl) flightRate(limit congestion.ByteCount) congestion.ByteCount {
    if d.narrow {return limit+limit/4}
    return d.target(limit)
}
func (d *boundedControl) mark() {
    if d.marked {return}
    d.marked=true
    value:="140"
    if d.narrow {value="125"}
    if err:=os.WriteFile("flight-cap.trace",[]byte(value),0600); err!=nil {panic(err)}
}
"""
        tests += """
func TestFixedPacing(t *testing.T) {
    for _,mode:= range []string{"lift","lift125"} {
        t.Setenv("XCLI_HY2_PACING",mode)
        d:=NewInboundSender(1000000,false).bounded
        if d==nil || !d.lift || d.narrow!=(mode=="lift125") {t.Fatal(mode)}
        d.observe(time.Second,40*time.Millisecond,40*time.Millisecond,1000000,[]congestion.AckedPacketInfo{{BytesAcked:1000}})
        d.boost,d.fast=true,true
        expected:=congestion.ByteCount(1400000)
        if mode=="lift125" {expected=1250000}
        if d.target(1000000)!=1400000 || d.flightRate(1000000)!=expected {t.Fatal(mode,d)}
    }
}
"""
    original = build.overlay
    def overlay(src, tmp):
        spec = original(src, tmp)
        path = Path(json.loads(spec.read_text())["Replace"][str(src/build.BRUTAL/"brutal.go")])
        anchor = "if cwnd < b.maxDatagramSize"
        path.write_text(change(path.read_text(), anchor, """if d := b.bounded; d != nil && d.fast && d.boost && b.rttStats.MinRTT() > 0 {
            cwnd = congestion.ByteCount(float64(d.target(b.bps))*b.rttStats.MinRTT().Seconds())
        }
        """+anchor))
        if caps:
            path.write_text(change(path.read_text(), "cwnd = congestion.ByteCount(float64(d.target(b.bps))",
                                   "d.mark()\n cwnd = congestion.ByteCount(float64(d.flightRate(b.bps))"))
        subprocess.run(["gofmt", "-w", str(path)],check=True)
        return spec

    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        (tmp/"bounded.go.inc").write_text(s)
        (tmp/"bounded_test.go.inc").write_text(tests)
        build.ROOT = tmp
        build.overlay = overlay
        try:
            build.build(source, output)
        finally:
            build.ROOT = root
            build.overlay = original


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--caps", action="store_true")
    args = parser.parse_args()
    experiment(args.source, args.output, caps=args.caps)
