
// The overlay is only built for synthetic 64 MiB uploads. ReceiveStream
// serializes UpdateHighestReceived and GetWindowUpdate. Neither reader
// callbacks nor packet writers access this diagnostic state.
var rxMode = os.Getenv("XCLI_CREDIT_RX")

var rxDetail = os.Getenv("XCLI_RX_DETAIL") == "1"

// The initial offset advertised to the peer is unchanged. Only the
// local refill target is smaller. Let the initial grant drain naturally.
func refillSize(initial, maximum protocol.ByteCount) protocol.ByteCount {
    if (rxMode == "glide" || rxMode == "restore" || rxMode == "step") && initial == 8<<20 && maximum == initial { return 704<<10 }
    return initial
}

func (c *receiveFlowController) holdRefill() bool {
    if rxMode == "step" && c.receiveWindowSize == 896<<10 && c.maxReceiveWindowSize == 8<<20 { return true }
    if c.receiveWindowSize != 704<<10 { return false }
    if (rxMode == "glide" || rxMode == "restore" || rxMode == "step") { return c.maxReceiveWindowSize == 8<<20 }
    return (rxMode == "adaptive" || rxMode == "early") && c.maxReceiveWindowSize == 2048<<10
}

// Use the previous grant watermark, not bytesRead. Crossing the boundary
// between scheduling and emitting MAX_STREAM_DATA must not cancel it.
func (c *receiveFlowController) earlyCredit() bool {
    return rxMode == "early" && c.receiveWindowSize == 704<<10 &&
        c.maxReceiveWindowSize == 2048<<10 && c.receiveWindow-c.receiveWindowSize < 8<<20
}

type rxObservation struct {
    updates, early, startupLow protocol.ByteCount
    initial, late, deep, largest, trigger, promoted, low, samples, minimum protocol.ByteCount
    recorded bool
}

func (c *streamFlowController) observeCredit(offset protocol.ByteCount) {
    t := &c.rx
    if t.recorded { return }
    if t.initial == 0 {
        t.initial = c.receiveWindow
        t.minimum = t.initial
    }
    if offset < c.highestReceived {
        behind := c.highestReceived-offset
        t.late++
        t.largest = max(t.largest, behind)
        if behind >= 128<<10 {
            t.deep++
            if t.trigger == 0 {
                t.trigger = c.highestReceived
                // Restore the normal threshold for the next read, leaving
                // the published offset and queued updates untouched.
                if rxMode == "restore" {
                    c.mutex.Lock()
                    if c.holdRefill() {
                        c.receiveWindowSize = c.maxReceiveWindowSize
                        t.promoted = t.trigger
                    }
                    c.mutex.Unlock()
                }
            }
        }
    }
    if offset <= c.highestReceived || offset > c.receiveWindow { return }
    remaining := c.receiveWindow-offset
    t.samples++
    t.minimum = min(t.minimum, remaining)
    if remaining < 64<<10 {
        t.low++
        if offset <= 8<<20 { t.startupLow++ }
    }
    if offset >= 64<<20 {
        t.recorded = true
        f, err := os.OpenFile("credit.trace", os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0600)
        if err != nil { panic(err) }
        detail := ""
        if rxDetail { detail = fmt.Sprintf(" %d %d %d", t.updates, t.early, t.startupLow) }
        _, err = fmt.Fprintf(f, "%d %d %d %d %d %d %d %d %d %d%s\n",
            t.initial, t.samples, t.low, t.minimum, t.late, t.deep, t.largest,
            t.trigger, t.promoted, c.receiveWindowSize, detail)
        if err != nil { panic(err) }
        if err := f.Close(); err != nil { panic(err) }
    }
}

// Called under the flow-controller lock. Do not revoke published credit,
// exceed the configured maximum, or bypass connection-level flow control.
func (c *streamFlowController) grantCredit() {
    if !c.holdRefill() || c.rx.trigger == 0 || c.rx.promoted != 0 ||
        !c.hasWindowUpdate() { return }
    c.rx.promoted = c.highestReceived
    // Give reordered streams a bounded extra margin without the
    // eight MiB steady-state refill. Never shrink published credit.
    if rxMode == "step" {
        c.receiveWindowSize = 896<<10
    } else {
        c.receiveWindowSize = c.maxReceiveWindowSize
    }
}
