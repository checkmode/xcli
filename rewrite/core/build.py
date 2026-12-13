"""Build a standalone, opt-in XCLI Hysteria2 server from the pinned Xray module."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
HY = Path("transport/internet/hysteria")
BRUTAL = HY / "congestion/brutal"
REVISION = "1b1647cd9ddf0abc34b981d4611fc03bcac1ca74"
TREE = "0d7ccae71b5b4d4a08f68111b76618f909e08d0bd9dd96d63d69d93031735cc6"


def verify(source):
    digest = hashlib.sha256()
    for path in sorted(source.rglob("*"), key=lambda p: p.relative_to(source).as_posix()):
        if path.is_symlink():
            raise ValueError("unexpected link in module")
        if path.is_file():
            digest.update(path.relative_to(source).as_posix().encode()+b"\0"+hashlib.sha256(path.read_bytes()).digest())
    if digest.hexdigest() != TREE:
        raise ValueError("requires pristine Xray module "+REVISION)


def replace(text, anchor, value):
    if text.count(anchor) != 1:
        raise ValueError("unexpected Xray source layout")
    return text.replace(anchor, value)


def overlay(source, tmp):
    hub = HY / "hub.go"
    sender = BRUTAL / "brutal.go"
    h = replace((source/hub).read_text(), 'import (', '''import (
    "github.com/xtls/xray-core/transport/internet/hysteria/congestion/brutal"''')
    h = replace(h, "type Listener struct {", """type Listener struct {
    pacingPort int
    pacingNotice sync.Once""")
    h = replace(h, "type httpHandler struct {", """type httpHandler struct {
    pacingPort int
    pacingNotice *sync.Once""")
    h = replace(h, "l := &Listener{", "l := &Listener{pacingPort: int(port),")
    h = replace(h, "handler := &httpHandler{", """handler := &httpHandler{
        pacingPort: l.pacingPort, pacingNotice: &l.pacingNotice,""")
    h = replace(h, "congestion.UseBrutal(conn, quicParams.BrutalUp, quicParams.BrutalDisableLossCompensation)",
                """sender := brutal.NewPortSender(quicParams.BrutalUp, quicParams.BrutalDisableLossCompensation, h.pacingPort)
                conn.SetCongestionControl(sender)
                h.pacingNotice.Do(func() {
                    mode := "stock"
                    if sender.Bounded() { mode = "bounded" }
                    errors.LogInfo(context.Background(), "XCLI HY2 sender=", mode, " port=", strconv.Itoa(h.pacingPort))
                })""")
    s = replace((source/sender).read_text(), "type BrutalSender struct {", """type BrutalSender struct {
    bounded *boundedControl""")
    s = replace(s, "return congestion.ByteCount(float64(bs.bps)", """if bs.bounded != nil { return bs.bounded.target(bs.bps) }
        return congestion.ByteCount(float64(bs.bps)""")
    s = replace(s, "if cwnd < b.maxDatagramSize", """if b.bounded != nil && b.rttStats.MinRTT() > 0 {
        cwnd = congestion.ByteCount(float64(b.bounded.rate)*(b.rttStats.MinRTT().Seconds()*1.25))
    }
    if cwnd < b.maxDatagramSize""")
    sent = "b.pacer.SentPacket(sentTime, bytes)"
    s = replace(s, sent, sent+"""
    if b.bounded != nil { b.bounded.charge(time.Duration(sentTime), bytes, b.bps) }""")
    ack = "b.updateAckRate(currentTimestamp)"
    s = replace(s, ack, ack+"""
    if b.bounded != nil && b.rttStats != nil {
        b.bounded.observe(time.Duration(eventTime), b.rttStats.MinRTT(), b.rttStats.SmoothedRTT(), b.bps, ackedPackets)
    }""")
    files = {}
    for path, data in ((hub, h), (sender, s+(ROOT/"bounded.go.inc").read_text()),
                       (BRUTAL/"bounded_test.go", (ROOT/"bounded_test.go.inc").read_text())):
        target = tmp/path.name
        target.write_text(data)
        files[str(source/path)] = str(target)
    subprocess.run(["gofmt", "-w", *files.values()], check=True)
    spec = tmp/"overlay.json"
    spec.write_text(json.dumps({"Replace": files}))
    return spec


def build(source, output):
    source = source.resolve(strict=True)
    verify(source)
    env = dict(os.environ, GOWORK="off", GOFLAGS="", GOTOOLCHAIN="local", GOENV="off")
    version = subprocess.check_output(["go", "env", "GOVERSION"], env=env, text=True).strip()
    if version != "go1.27.5":
        raise ValueError("expected Go 1.27.5")
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory).resolve()
        # Go forbids overlay replacements inside its module cache.
        cache = subprocess.check_output(["go", "env", "GOMODCACHE"], env=env, text=True).strip()
        if cache and source.is_relative_to(Path(cache).resolve()):
            source = Path(shutil.copytree(source, tmp/"core", symlinks=True))
            verify(source)
        flags = ["-mod=readonly", "-overlay", str(overlay(source, tmp))]
        if output is None:
            result = subprocess.run(["go", "test", "-race", "-count=1", "-json", *flags, "./"+str(BRUTAL)],
                                    cwd=source, env=env, text=True, stdout=subprocess.PIPE)
            passed = set()
            for line in result.stdout.splitlines():
                event = json.loads(line)
                if event.get("Action") == "pass":
                    passed.add(event.get("Test"))
                if "Output" in event:
                    print(event["Output"], end="")
            result.check_returncode()
            if not {"TestPortSelection", "TestBoundedResponse", "TestInboundOptIn"} <= passed:
                raise ValueError("missing sender overlay tests")
            return
        env.update(GOOS="linux", GOARCH="amd64", GOAMD64="v1", CGO_ENABLED="0")
        binary = tmp/"xray"
        subprocess.run(["go", "build", *flags, "-trimpath", "-buildvcs=false", "-ldflags=-s -w",
                        "-o", binary, "./main"], cwd=source, env=env, check=True)
        data = binary.read_bytes()
        if b"XCLI_HY2_PACING" not in data or b"bounded-port:" not in data or any(key in data for key in
                (b"XCLI_PACING_FIXTURE", b"XCLI_CREDIT_RX", b"XCLI_RESERVE_FIXTURE", b"reserve.counts")):
            raise ValueError("unexpected sender build")
        with output.open("xb") as stream:
            stream.write(data)
        output.chmod(0o755)
        print(hashlib.sha256(data).hexdigest(), output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", nargs="?", type=Path, help="Linux amd64 executable. Omit for native race tests.")
    args = parser.parse_args()
    build(args.source, args.output)
