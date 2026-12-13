"""Exercise the standalone sender and lab controller on the same deterministic event stream."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"rewrite/core"))
from build import BRUTAL, overlay, verify

TEST = """
package brutal

import (
    "math/rand"
    "sync"
    "testing"
    "time"
    "github.com/apernet/quic-go/congestion"
)

func TestBoundedEquivalence(t *testing.T) {
    rng := rand.New(rand.NewSource(41))
    for _, limit := range []congestion.ByteCount{125000,7500000,125000000} {
        a := deliveryControl{rate:limit, rapid:true, ledger:true, bounded:true}
        b := boundedControl{rate:limit}
        now := time.Second
        for i:=0; i<100000; i++ {
            now += time.Duration(rng.Intn(700))*time.Microsecond
            if i%7001 == 0 { now += time.Second }
            if i%9001 == 0 { now -= time.Second }
            size := congestion.ByteCount(500+rng.Intn(950))
            a.charge(now,size,limit)
            b.charge(now,size,limit)
            base := time.Duration(5+(i/10000)*10)*time.Millisecond
            if i%4 == 0 {
                smooth := base
                if i%3000 < 1000 { smooth += 25*time.Millisecond }
                ack := []congestion.AckedPacketInfo{{BytesAcked: size}, {BytesAcked: size*10}}
                a.observe(now,base,smooth,limit,ack)
                b.observe(now,base,smooth,limit,ack)
            }
            if a.target(limit)!=b.target(limit) || a.rate!=b.rate || a.boost!=b.boost ||
                a.clean!=b.clean || a.bank!=b.bank || a.delivered!=b.delivered ||
                a.flightWindow(limit,base)!=congestion.ByteCount(float64(b.rate)*(base.Seconds()*1.25)) {
                t.Fatalf("mismatch at limit %d event %d",limit,i)
            }
        }
    }
}
"""


def main(source):
    source = source.resolve(strict=True)
    verify(source)
    ref = (HERE/"pacing.go.inc").read_text()
    ref = ref[:ref.index("type sendTrace struct")]+ref[ref.index("func (d *deliveryControl) flightWindow"):ref.index("func (d *deliveryControl) snapshot")]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        spec = overlay(source, root)
        mapping = json.loads(spec.read_text())
        test = root/"equivalence_test.go"
        test.write_text(TEST+ref)
        mapping["Replace"][str(source/BRUTAL/test.name)] = str(test)
        spec.write_text(json.dumps(mapping))
        subprocess.run(["go", "test", "-race", "-count=1", "-mod=readonly", "-overlay", str(spec),
                        "./"+str(BRUTAL)], cwd=source, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    main(parser.parse_args().source)
