"""Isolated Hysteria2 2x2 experiment with a sender-side byte meter."""
import argparse
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"rewrite/core"))
import build


def experiment(source, output, *, feedback=False, probe=False, threshold=False):
    root = build.ROOT
    s = (root/"bounded.go.inc").read_text()
    change = build.replace
    s = change(s, "clean, boost bool", "clean, boost, capped, fast bool\n    meter *sendMeter")
    s = change(s, 'if os.Getenv("XCLI_HY2_PACING") == "bounded"', '''mode := os.Getenv("XCLI_HY2_PACING")
    grid := mode=="grid00" || mode=="grid01" || mode=="grid10" || mode=="grid11"
    if (mode=="bounded" || grid)''')
    s = change(s, "{rate:b.bps}", '''{rate:b.bps}
        if grid {
            b.bounded.capped = mode[4]=='1'
            b.bounded.fast = mode[5]=='1'
            b.bounded.meter = &sendMeter{mode:mode}
        }''')
    s = change(s, "{rate:d.rate,", "{fast:d.fast, capped:d.capped, meter:d.meter, rate:d.rate,")
    s = change(s, "step = d.rate/4", """step = d.rate/4
        if d.fast { step = max(step,(limit-d.rate)/2) }""")
    s = change(s, "gap := now-d.sentAt", """if d.meter != nil {
        d.meter.record(now,size,d.target(limit))
    }
    if d.capped { return }
    gap := now-d.sentAt""")
    s += """
// Relative 100 ms bins. Stop logging after the first 15 seconds,
// including only closed bins. One private process and connection per trial.
type sendMeter struct {
    mode string
    start time.Duration
    index int
    total, peak congestion.ByteCount
    active bool
}

func (m *sendMeter) record(now time.Duration, size,target congestion.ByteCount) {
    if m.index >= 150 { return }
    if !m.active { m.start, m.active = now,true }
    next := min(150,int((now-m.start)/(100*time.Millisecond)))
    if next > m.index {
        f, err := os.OpenFile("grid.trace",os.O_CREATE|os.O_WRONLY|os.O_APPEND,0600)
        if err != nil { panic(err) }
        for m.index < next {
            if _, err = fmt.Fprintln(f,m.mode,m.index,m.total,m.peak); err!=nil { panic(err) }
            m.index++
            m.total,m.peak = 0,0
        }
        if err = f.Close(); err!=nil { panic(err) }
    }
    m.total += size
    m.peak = max(m.peak,target)
}
"""
    tests = (root/"bounded_test.go.inc").read_text()+"""
func TestGrid(t *testing.T) {
    t.Chdir(t.TempDir())
    for _,mode := range []string{"grid00","grid01","grid10","grid11"} {
        t.Setenv("XCLI_HY2_PACING",mode)
        d := NewInboundSender(7500000,false).bounded
        if d==nil || d.fast!=(mode[5]=='1') || d.capped!=(mode[4]=='1') { t.Fatal(mode) }
        d.rate = 3000000
        for i:=0; i<3; i++ {
            now:=time.Second+time.Duration(i)*80*time.Millisecond
            d.charge(now,1200,7500000)
            d.observe(now,40*time.Millisecond,40*time.Millisecond,7500000,[]congestion.AckedPacketInfo{{BytesAcked:600000}})
        }
        if d.meter.index!=1 || d.meter.total!=1200 || (d.rate>5000000)!=d.fast { t.Fatal(mode,d) }
        if d.capped && (d.bank!=0 || d.boost) { t.Fatal(mode) }
    }
}
"""
    if probe or threshold:
        if feedback:
            raise ValueError("choose one overlay")
        s = change(s, "meter *sendMeter", "meter *sendMeter\n    probing bool\n    pulse ratePulse")
        s = change(s, 'grid := mode=="grid00"', 'grid := mode=="rttbase" || mode=="rttprobe" || mode=="grid00"')
        s = change(s, "b.bounded.fast = mode[5]=='1'", """b.bounded.fast = mode[5]=='1'
            b.bounded.probing = mode=="rttprobe" """)
        s = change(s, "{fast:d.fast,", "{probing:d.probing, fast:d.fast,")
        s = change(s, "if d.boost {", "if d.pulse.extra>0 && d.pulse.stopped==0 {return d.rate+d.pulse.extra}; if d.boost {")
        s = change(s, "if d.capped { return }", "d.pulse.account(now,size); if d.capped { return }")
        s = change(s, "if total < 16*1024 { return }", "if total < 16*1024 { d.pulse=ratePulse{}; return }")
        s = change(s, "delay := smooth-base", """delay := smooth-base
    before,p:=d.rate,d.pulse
    accepted:=d.measurePulse(now,base,delay,delivered,limit)""")
        s = change(s, "d.rate = min(limit, d.rate+step)", """if accepted { step=max(step,(limit-d.rate)/2) }
        d.rate = min(limit, d.rate+step)
        if d.clean && p.extra==0 { d.beginPulse(now,base,limit) }""")
        s = change(s, "d.bank >= interval/4\n    }", """d.bank >= interval/4
    }
    d.logPulse(now,base,delay,delivered,before,p,accepted)""")
        s += Path(__file__).with_name("rttprobe.go.inc").read_text()
        tests += Path(__file__).with_name("rttprobe_test.go.inc").read_text()
    if threshold:
        s = change(s, 'mode=="rttbase" || mode=="rttprobe"', 'mode=="rttbase" || mode=="rttloose" || mode=="rttprobe"')
        s = change(s, 'b.bounded.probing = mode=="rttprobe"', 'b.bounded.probing = mode=="rttprobe" || mode=="rttloose"')
        s = change(s, "return delay<max(2*time.Millisecond,base/24) && delivered>=d.rate*102/100", """threshold := congestion.ByteCount(102)
    if d.meter!=nil && d.meter.mode=="rttloose" { threshold=101 }
    return delay<max(2*time.Millisecond,base/24) && delivered>=d.rate*threshold/100""")
        tests += """
func TestThreshold(t *testing.T) {
    for _,mode:=range []string{"rttprobe","rttloose"} {
        t.Setenv("XCLI_HY2_PACING",mode)
        d:=NewInboundSender(8000000,false).bounded
        if !d.probing || d.fast || d.capped { t.Fatal(mode) }
        d.rate=4000000
        for _,v:= range []congestion.ByteCount{4039999,4040000,4079999,4080000} {
            d.beginPulse(time.Second,40*time.Millisecond,8000000)
            d.pulse.account(time.Second+40*time.Millisecond,1200)
            ok:=d.measurePulse(time.Second+80*time.Millisecond,40*time.Millisecond,0,v,8000000)
            if ok!=(v>=4080000 || (mode=="rttloose" && v>=4040000)) { t.Fatal(mode,v) }
        }
    }
}
"""
    if feedback:
        s = change(s, "meter *sendMeter", "meter *sendMeter\n    feedback bool\n    blocked congestion.ByteCount")
        s = change(s, 'grid := mode=="grid00"', 'grid := mode=="fbbase" || mode=="fbfast" || mode=="fback" || mode=="grid00"')
        s = change(s, "b.bounded.fast = mode[5]=='1'", """b.bounded.fast = mode=="fbfast" || (len(mode)==6 && mode[5]=='1')
            b.bounded.feedback = mode=="fback" """)
        s = change(s, "{fast:d.fast,", "{feedback:d.feedback, fast:d.fast,")
        s = change(s, "delay := smooth-base", """delay := smooth-base
    before, jumped := d.rate, false""")
        s = change(s, "d.rate = max(limit/10,", "d.blocked = delivered; d.rate = max(limit/10,")
        s = change(s, "if d.fast { step = max(step,(limit-d.rate)/2) }", """if (d.fast || (d.feedback && d.allowJump(delivered))) && (limit-d.rate)/2 > step {
            step = (limit-d.rate)/2
            jumped = true
        }""")
        s = change(s, "d.bank >= interval/4\n    }", """d.bank >= interval/4
    }
    d.decision(before, delivered, base, delay, jumped)""")
        s += Path(__file__).with_name("feedback.go.inc").read_text()
        tests += Path(__file__).with_name("feedback_test.go.inc").read_text()
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        (tmp/"bounded.go.inc").write_text(s)
        (tmp/"bounded_test.go.inc").write_text(tests)
        build.ROOT = tmp
        try:
            build.build(source, output)
        finally:
            build.ROOT = root


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--feedback", action="store_true")
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--threshold", action="store_true")
    args = parser.parse_args()
    experiment(args.source, args.output, feedback=args.feedback, probe=args.probe, threshold=args.threshold)
