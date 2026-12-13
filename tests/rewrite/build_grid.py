"""Isolated Hysteria2 2x2 experiment with a sender-side byte meter."""
import argparse
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"rewrite/core"))
import build


def experiment(source, output):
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
    args = parser.parse_args()
    experiment(args.source, args.output)
