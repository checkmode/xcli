"""Lab only. Compare faster recovery without pacing above the configured rate."""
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
    s = change(s, "clean, boost bool", "clean, boost, ceiling bool")
    s = change(s, 'if os.Getenv("XCLI_HY2_PACING") == "bounded"', '''mode := os.Getenv("XCLI_HY2_PACING")
    if (mode == "bounded" || mode == "ceiling")''')
    s = change(s, "{rate:b.bps}", '{rate:b.bps, ceiling:mode=="ceiling"}')
    s = change(s, "{rate:d.rate,", "{ceiling:d.ceiling, rate:d.rate,")
    s = change(s, "if d.boost {", "if d.ceiling { return min(limit,d.rate) }; if d.boost {")
    s = change(s, "step = d.rate/4", """step = d.rate/4
        // Probe halfway back to the nominal rate after two clean intervals.
        if d.ceiling { step = max(step, (limit-d.rate)/2) }""")
    s = change(s, "gap := now-d.sentAt", "if d.ceiling { return }; gap := now-d.sentAt")
    tests = (root/"bounded_test.go.inc").read_text()+"""
func TestCeiling(t *testing.T) {
    t.Setenv("XCLI_HY2_PACING", "ceiling")
    b := NewInboundSender(7500000, false)
    d := b.bounded
    if d == nil || !d.ceiling || NewInboundSender(7500000,true).bounded != nil { t.Fatal("mode") }
    for i := 0; i < 1000; i++ {
        now := time.Duration(i+1)*80*time.Millisecond
        smooth := 40*time.Millisecond
        if i%10 == 1 { smooth *= 2 }
        d.charge(now, 1400, b.bps)
        d.observe(now,40*time.Millisecond,smooth,b.bps,[]congestion.AckedPacketInfo{{BytesAcked:600000}})
        if d.target(b.bps)>b.bps || d.boost || d.bank!=0 || !d.ceiling { t.Fatal(i,d) }
        if i%10==1 && d.rate>=b.bps { t.Fatal("no backoff") }
        if i%10==9 && d.rate!=b.bps { t.Fatal("no recovery") }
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
