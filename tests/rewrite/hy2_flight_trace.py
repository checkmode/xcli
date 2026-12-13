"""Clock-aligned lab instrumentation for Reserve and the stock policy."""
import subprocess

import build


def patch(tmp):
    path = tmp / "brutal.go"
    body = build.replace(path.read_text(), "import (", 'import (\n "golang.org/x/sys/unix"')
    body = build.replace(body, "type BrutalSender struct {", """type BrutalSender struct {
    labPort int
    labLast time.Duration
    labSent, labAcked congestion.ByteCount
    labChecks, labBlocked uint64""")
    body = build.replace(body, "b := NewInboundSender(bps, disableLossCompensation)",
                         "b := NewInboundSender(bps, disableLossCompensation)\n b.labPort = port")
    body = build.replace(body, "return bytesInFlight <= b.GetCongestionWindow()", """
    ok := bytesInFlight <= b.GetCongestionWindow()
    if b.labPort != 0 {
        b.labChecks++
        if !ok { b.labBlocked++ }
    }
    return ok""")
    body = build.replace(body, "b.pacer.SentPacket(sentTime, bytes)",
                         "b.pacer.SentPacket(sentTime, bytes)\n b.labSent += bytes")
    anchor = "b.updateAckRate(currentTimestamp)"
    body = build.replace(body, anchor, anchor + r"""
    if b.labPort != 0 && b.rttStats != nil {
        for _, p := range ackedPackets { b.labAcked += p.BytesAcked }
        now := time.Duration(eventTime)
        if now-b.labLast >= 10*time.Millisecond && len(ackedPackets)>0 {
            b.labLast = now
            var ts unix.Timespec
            if err := unix.ClockGettime(unix.CLOCK_MONOTONIC, &ts); err != nil { panic(err) }
            rate := congestion.ByteCount(float64(b.bps)/b.ackRate)
            if b.bounded != nil { rate = b.bounded.target(b.bps) }
            fmt.Printf("LAB_FLIGHT %d %d %d %d %d %d %d %d %d %d\n",
                b.labPort, ts.Nano(), b.labSent, b.labAcked, priorInFlight,
                b.GetCongestionWindow(), rate, b.rttStats.SmoothedRTT(), b.labChecks, b.labBlocked)
        }
    }""")
    path.write_text(body)
    subprocess.run(["gofmt", "-w", path], check=True)
