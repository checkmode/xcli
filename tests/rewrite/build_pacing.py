"""Build a disposable Xray server for the private Hysteria2 pacing experiment."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

PACKAGE = "transport/internet/hysteria/congestion/brutal"
SHA = "b60f1ccf6ceabb5fbd370b7ea8c016105226a3c8a5e7f9ae7f41dcd12bdccbc4"


def render(raw):
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("requires Xray 1b1647c brutal.go")
    text = raw.decode().replace('import (', 'import (\n "sync"').replace("type BrutalSender struct {", """type BrutalSender struct {
        trace *sendTrace
        trial *deliveryControl""").replace("bs.pacer = ", """
    mode := os.Getenv("XCLI_PACING_FIXTURE")
    if os.Getenv("XCLI_PACING_TRACE") == "1" { bs.trace = &sendTrace{} }
    slope := mode == "slope"
    ledger := mode == "ledger" || mode == "bounded" || slope
    margin := os.Getenv("XCLI_FLIGHT_LIMIT")
    pulse := mode == "pulse"
    balance := mode == "balance" || mode == "catchup"
    credit := mode == "credit" || mode == "carry"
    if mode == "adaptive" || mode == "flight" || mode == "rapid" || credit || balance || pulse || ledger {
        bs.trial = &deliveryControl{rate: bs.bps, flightOnly: mode == "flight", rapid: mode == "rapid" || credit || balance || pulse || ledger, pulse: pulse,
            ledger: ledger && !disableLossCompensation, bounded: mode == "bounded" || slope, slope: slope,
            trim: mode == "bounded" && (margin == "trim" || margin == "lease" || margin == "elastic"),
            lease: mode == "bounded" && (margin == "lease" || margin == "elastic"),
            revoke: mode == "bounded" && (margin == "lease" || margin == "revoke"),
            sampleFlight: mode == "bounded" && os.Getenv("XCLI_FLIGHT_TRACE") == "1",
            balance: balance, catchup: mode == "catchup",
            compensate: credit && !disableLossCompensation, carry: mode == "carry"}
    }
    bs.pacer = """).replace("return congestion.ByteCount(float64(bs.bps)", """
        if bs.trial != nil && !bs.trial.flightOnly { return bs.trial.target(bs.bps) }
        return congestion.ByteCount(float64(bs.bps)""").replace("if cwnd < b.maxDatagramSize", """
    if b.trial != nil && b.rttStats.MinRTT() > 0 {
        cwnd = b.trial.flightWindow(b.bps, b.rttStats.MinRTT())
    }
    if cwnd < b.maxDatagramSize""").replace("b.pacer.SentPacket(sentTime, bytes)", """
    if b.trial != nil && b.trial.compensate {
        b.trial.expire(time.Duration(sentTime), b.bps)
    }
    if b.trace != nil { b.trace.record(b, time.Duration(sentTime), bytes) }
    b.pacer.SentPacket(sentTime, bytes)
    if b.trial != nil && b.trial.ledger {
        b.trial.charge(time.Duration(sentTime), bytes, b.bps)
    }
    """).replace("b.updateAckRate(currentTimestamp)", """
    b.updateAckRate(currentTimestamp)
    if b.trial != nil && b.rttStats != nil {
        b.trial.observe(time.Duration(eventTime), b.rttStats.MinRTT(), b.rttStats.SmoothedRTT(),
                        b.bps, ackedPackets)
        if b.trial.sampleFlight {
            b.trial.snapshot(b, time.Duration(eventTime), priorInFlight, ackedPackets)
        }
    }""")
    return text + Path(__file__).with_name("pacing.go.inc").read_text()


def overlay_files(source, root, *, race):
    package = source / PACKAGE
    path = root / "brutal.go"
    path.write_text(render((package / path.name).read_bytes()))
    subprocess.run(["gofmt", "-w", path], check=True)
    files = {str(package / path.name): str(path)}
    if race:
        files[str(package / "pacing_test.go")] = str(Path(__file__).resolve().with_name("pacing_test.go.inc"))
    return files


def build(source, output):
    source = source.resolve(strict=True)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        files = overlay_files(source, root, race=not output)
        overlay = root / "overlay.json"
        if not output:
            files[str(package / "pacing_test.go")] = str(Path(__file__).resolve().with_name("pacing_test.go.inc"))
        overlay.write_text(json.dumps({"Replace": files}))
        flags = ["-mod=readonly", "-overlay", str(overlay)]
        if not output:
            subprocess.run(["go", "test", "-race", "-count=1", *flags, "./"+PACKAGE], cwd=source, check=True)
            return
        binary = root / "trial"
        subprocess.run(["go", "build", *flags, "-trimpath", "-buildvcs=false", "-ldflags=-s -w",
                        "-o", binary, "./main"], cwd=source, check=True)
        with output.open("xb") as stream:
            stream.write(binary.read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, nargs="?", help="omit to run native race tests")
    args = parser.parse_args()
    build(args.source, args.output)
