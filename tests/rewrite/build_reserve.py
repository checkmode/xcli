"""Build a Linux-only, synthetic SOCKS exit experiment via a Go overlay."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


HASHES = {
    "client.go": "10703a673c0f7ce689297cba49f2e07a4b9e78e23a69ce80c2401d1972d76546",
    "protocol.go": "3b6723cb8c358da8ca26c7f4672b578a3e9de5bd30c291e7ee5da30df5195cbd",
}


def render(name, raw, *, burst=False, window=False, ttl=1, meter=False, demand=False, predict=False, cohort=False, split_exit=False):
    if hashlib.sha256(raw).hexdigest() != HASHES[name]:
        raise ValueError("requires unmodified Xray 1b1647c SOCKS source")
    text = raw.decode()
    if name == "protocol.go":
        # Split just the greeting. Authentication and CONNECT always run.
        a = text.index("func ClientHandshake(")
        b = text.index("common.Must2(b.Write([]byte{socks5Version, 0x01, authByte}))", a)
        c = text.index("if authByte == authPassword {", b)
        greeting = text[b:c].replace("return nil, ", "return ")
        return text[:a] + """
func selectMethod(reader io.Reader, writer io.Writer, authByte byte, b *buf.Buffer) error {
    """ + greeting + """
    return nil
}
func ClientHandshake(request *protocol.RequestHeader, reader io.Reader, writer io.Writer) (*protocol.RequestHeader, error) {
    return handshakeWithMethod(request, reader, writer, false)
}
""" + text[a:b].replace("ClientHandshake(", "handshakeWithMethod(").replace(
            "writer io.Writer)", "writer io.Writer, prepared bool)") + """
    if !prepared {
        if err := selectMethod(reader, writer, authByte, b); err != nil { return nil, err }
    }
    """ + text[c:]
    text = text.replace('"context"', '"context"\n "os"\n "sync"\n "syscall"', 1)
    text = text.replace("type Client struct {", "type Client struct {\n reserve singleReserve", 1)
    text = text.replace("if err := retry.ExponentialBackoff", """
    mode := os.Getenv("XCLI_RESERVE_FIXTURE")
    if (mode == "warm" || mode == "cut") && server.User != nil &&
        destination.Network == net.Network_TCP && destination.Address.String() == "192.0.2.1" &&
        destination.Port == 443 && dest.Address.String() == "127.0.0.1" && dest.Port == 19444 {
        conn = c.reserve.take(dialer, dest, mode)
    }
    prepared := conn != nil
    if !prepared {
    if err := retry.ExponentialBackoff""", 1).replace("defer func() {", "}\n defer func() {", 1)
    text = text.replace("ClientHandshake(request, conn, conn)",
                        "handshakeWithMethod(request, conn, conn, prepared)", 1)
    reserve = Path(__file__).with_name("reserve_linux.go.inc").read_text()
    if ttl not in (1, 3):
        raise ValueError("invalid expiry")
    if ttl == 3:
        reserve = reserve.replace("r.expires = time.Now().Add(time.Second)",
                                  "r.expires = time.Now().Add(3*time.Second)")
        reserve = reserve.replace("time.AfterFunc(time.Second,", "time.AfterFunc(3*time.Second,")
    if window:
        text = text.replace("reserve singleReserve", "reserve windowReserve")
        reserve += Path(__file__).with_name("reserve_window.go.inc").read_text()
    if meter:
        text = text.replace('"context"', '"context"\n "encoding/binary"\n "strings"', 1)
        reserve = reserve.replace("func markReserve(", "func appendReserve(", 1)
        reserve += Path(__file__).with_name("reserve_meter.go.inc").read_text()
    if demand or predict:
        if not meter or window or ttl != 1:
            raise ValueError("demand trial requires one metered one-second slot")
        reserve = reserve.replace("type singleReserve struct {",
                                  "type singleReserve struct {\n    demand reserveDemand", 1)
        reserve = reserve.replace("    if !r.filling {",
                                  "    if r.demand.allow(time.Now(), conn != nil) && !r.filling {", 1)
        policy = "reserve_predict.go.inc" if predict else "reserve_demand.go.inc"
        reserve += Path(__file__).with_name(policy).read_text()
    if burst:
        if not demand or predict or cohort:
            raise ValueError("burst needs the one-slot demand trial")
        reserve = reserve.replace("type singleReserve struct {", "type singleReserve struct {\n    burst burstHistory", 1)
        reserve = reserve.replace("    if r.demand.allow", "    r.burst.observe(time.Now())\n    if r.demand.allow", 1)
        reserve = reserve.replace("r.expires = time.Now().Add(time.Second)",
                                  "ttl := r.burst.lifetime()\n    r.expires = time.Now().Add(ttl)", 1)
        reserve = reserve.replace("time.AfterFunc(time.Second,", "time.AfterFunc(ttl,", 1)
        reserve += Path(__file__).with_name("reserve_burst.go.inc").read_text()
    if cohort:
        if not meter or window or demand or predict or ttl != 1:
            raise ValueError("group comparison needs metering and the default one-second expiry")
        text = text.replace("reserve singleReserve", "reserve groupReserve")
        text = text.replace("conn = c.reserve.take(dialer, dest, mode)", """
        if groupMode == "join" || groupMode == "cadence" || groupMode == "forecast" || groupMode == "center" || groupMode == "follow" {
            c.reserve.waitPending(ctx)
            if ctx.Err() != nil { return ctx.Err() }
        }
        conn = c.reserve.take(dialer, dest, mode)""", 1)
        reserve += Path(__file__).with_name("reserve_cohort.go.inc").read_text()
    if split_exit:
        if not cohort:
            raise ValueError("split exits require per-outbound groups")
        guard = "dest.Port == 19444"
        if text.count(guard) != 1:
            raise ValueError("missing synthetic port guard")
        text = text.replace(guard, "(dest.Port == 19444 || dest.Port == 19447)")
    return text + reserve


def upload_overlay(source, temp, files):
    trace = Path(__file__).with_name("upload_trace.go.inc").read_text()
    ingress = source / "transport/internet/hysteria/conn.go"
    raw = ingress.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "d14c8699bc3c749ee0d186faebc0c8ae1fe56813854bfefc2c4d777fb6258c72":
        raise ValueError("requires unmodified Xray 1b1647c Hysteria connection")
    replacement = temp / "conn.go"
    text = raw.decode().replace('"context"', '"context"\n "os"\n "encoding/json"', 1)
    text = text.replace("type interConn struct {", "type interConn struct {\n upload uploadTrace", 1)
    text = text.replace("return c.stream.Read(b)", 'n, err := c.stream.Read(b)\n c.upload.add(n, "ingress.trace")\n return n, err', 1)
    replacement.write_text(text + trace)
    files[str(ingress)] = str(replacement)
    socks = Path(files[str(source / "proxy/socks/client.go")])
    text = socks.read_text().replace('"context"', '"context"\n "encoding/json"', 1)
    anchor = "buf.Copy(link.Reader, buf.NewWriter(conn),"
    if text.count(anchor) != 1:
        raise ValueError("missing SOCKS upload path")
    socks.write_text(text.replace(anchor, "buf.Copy(link.Reader, &uploadWriter{Writer: buf.NewWriter(conn)},") + trace + """
type uploadWriter struct {
    buf.Writer
    trace uploadTrace
}

func (w *uploadWriter) WriteMultiBuffer(mb buf.MultiBuffer) error {
    n := mb.Len()
    err := w.Writer.WriteMultiBuffer(mb)
    if err == nil { w.trace.add(int(n), "egress.trace") }
    return err
}
""")
    subprocess.run(["gofmt", "-w", str(replacement), str(socks)], check=True)


def probe_overlay(source, temp, files):
    original = source / "transport/internet/hysteria/congestion/bbr/bbr_sender.go"
    raw = original.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "2d4bf68f3479382dd22f5de133cc36235cbe4fe07be8f9057d4f6c9e6837d170":
        raise ValueError("requires unmodified Xray 1b1647c BBR sender")
    text = raw.decode()
    for anchor, name in (("b.mode = bbrModeProbeRtt", "enter"),
                         ("b.exitProbeRttAt = now.Add(probeRttTime)", "drained"),
                         ("if now.Sub(b.exitProbeRttAt) >= 0 && b.probeRttRoundPassed {", "leave")):
        if text.count(anchor) != 1:
            raise ValueError("ambiguous ProbeRTT marker")
        text = text.replace(anchor, anchor+'\n markProbe("'+name+'")')
    replacement = temp / "bbr_sender.go"
    replacement.write_text(text + """
func init() { markProbe("ready") }
func markProbe(phase string) {
    stamp := time.Now().UnixNano()
    if os.Getenv("XCLI_UPLOAD_TRACE") != "client" { return }
    f, err := os.OpenFile("probe.trace", os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0600)
    if err != nil { panic(err) }
    if _, err := fmt.Fprintln(f, phase, stamp); err != nil { panic(err) }
    if err := f.Close(); err != nil { panic(err) }
}
""")
    subprocess.run(["gofmt", "-w", str(replacement)], check=True)
    files[str(original)] = str(replacement)


def build(source, destination, *, race=False, burst=False, window=False, ttl=1, meter=False, demand=False, predict=False, cohort=False, pacing=False, upload=False, probe_events=False, split_exit=False, credit=False):
    source = source.resolve(strict=True)
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder)
        files = {}
        packages = ["./proxy/socks"]
        flags = []
        if credit:
            if not (split_exit and pacing and cohort):
                raise ValueError("credit requires the split-exit sender")
            import shutil
            from build_credit import MODULE, prepare
            # A relative dependency replacement avoids embedding a random
            # temporary path in Go module metadata.
            source = Path(shutil.copytree(source, temp/"core", ignore=shutil.ignore_patterns(".git"))).resolve()
            flags.append(prepare(source, temp, race))
            packages.append(MODULE)
        if pacing:
            from build_pacing import PACKAGE, overlay_files
            files.update(overlay_files(source, temp, race=race))
            packages.append("./"+PACKAGE)
        for name in HASHES:
            original = source / "proxy/socks" / name
            replacement = temp / name
            replacement.write_text(render(name, original.read_bytes(), burst=burst, window=window, ttl=ttl, meter=meter, demand=demand, predict=predict, cohort=cohort, split_exit=split_exit))
            subprocess.run(["gofmt", "-w", str(replacement)], check=True)
            files[str(original)] = str(replacement)
        if probe_events:
            if not upload:
                raise ValueError("client events require upload instrumentation")
            probe_overlay(source, temp, files)
            packages.append("./transport/internet/hysteria/congestion/bbr")
        if upload:
            if not (cohort and pacing):
                raise ValueError("upload instrumentation requires the combined trial")
            upload_overlay(source, temp, files)
        if race:
            if burst:
                files[str(source / "proxy/socks/reserve_burst_test.go")] = str(
                    Path(__file__).resolve().with_name("reserve_burst_test.go.inc"))
            if upload:
                files[str(source / "proxy/socks/upload_trace_test.go")] = str(
                    Path(__file__).resolve().with_name("upload_trace_test.go.inc"))
            if cohort:
                files[str(source / "proxy/socks/reserve_cohort_test.go")] = str(
                    Path(__file__).resolve().with_name("reserve_cohort_test.go.inc"))
            if predict:
                files[str(source / "proxy/socks/reserve_predict_test.go")] = str(
                    Path(__file__).resolve().with_name("reserve_predict_test.go.inc"))
            if demand or predict:
                files[str(source / "proxy/socks/reserve_demand_test.go")] = str(
                    Path(__file__).resolve().with_name("reserve_demand_test.go.inc"))
            if meter:
                files[str(source / "proxy/socks/reserve_meter_test.go")] = str(
                    Path(__file__).resolve().with_name("reserve_meter_test.go.inc"))
            if window:
                files[str(source / "proxy/socks/reserve_window_test.go")] = str(
                    Path(__file__).resolve().with_name("reserve_window_test.go.inc"))
            files[str(source / "proxy/socks/reserve_test.go")] = str(
                Path(__file__).resolve().with_name("reserve_test.go.inc"))
        overlay = temp / "overlay.json"
        overlay.write_text(json.dumps({"Replace": files}))
        if race:
            subprocess.run(["go", "test", "-race", "-mod=readonly", "-count=1",
                            *flags, "-overlay", str(overlay), *packages], cwd=source, check=True)
            return
        binary = temp / "trial"
        subprocess.run(["go", "build", "-mod=readonly", "-trimpath", "-buildvcs=false",
                        *flags, "-overlay", str(overlay), "-ldflags=-s -w", "-o", str(binary),
                        "./main"], cwd=source, check=True)
        payload = binary.read_bytes()
        if credit and not all(marker in payload for marker in
                              (b"XCLI_CREDIT_RX", b"XCLI_PACING_FIXTURE", b"XCLI_RESERVE_GROUP", b"reserve.counts")):
            raise ValueError("missing receive, pacing or reserve instrumentation")
        with destination.open("xb") as out:
            out.write(payload)
        destination.chmod(0o700)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", nargs="?", type=Path)
    parser.add_argument("--window", action="store_true", help="use four demand-filled slots")
    parser.add_argument("--ttl", type=int, choices=(1, 3), default=1, help="idle limit in seconds")
    parser.add_argument("--predict", action="store_true", help="include gap prediction on the synthetic exit")
    parser.add_argument("--demand", action="store_true", help="include the sparse traffic trial")
    parser.add_argument("--cohort", action="store_true", help="group near-simultaneous arrivals in the exit fixture")
    parser.add_argument("--meter", action="store_true", help="enable optional shared counter instrumentation")
    parser.add_argument("--pacing", action="store_true", help="include the isolated Hysteria2 sender overlay")
    parser.add_argument("--probe-events", action="store_true", help="trace client BBR phase boundaries")
    parser.add_argument("--upload", action="store_true", help="timestamp synthetic ingress and exit writes")
    parser.add_argument("--split-exit", action="store_true", help="enable the second synthetic loopback exit")
    parser.add_argument("--credit", action="store_true", help="test late-frame receive credit")
    parser.add_argument("--burst", action="store_true", help="extend one unused socket only after three short gaps")
    parser.add_argument("--race", action="store_true")
    args = parser.parse_args()
    if args.race == bool(args.destination):
        parser.error("choose either --race or a destination")
    build(args.source, args.destination, race=args.race, burst=args.burst, window=args.window, ttl=args.ttl, meter=args.meter, demand=args.demand, predict=args.predict, cohort=args.cohort, pacing=args.pacing, upload=args.upload, probe_events=args.probe_events, split_exit=args.split_exit, credit=args.credit)
