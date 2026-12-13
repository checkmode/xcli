
// The overlay is only built for synthetic 64 MiB uploads. ReceiveStream
// serializes UpdateHighestReceived and GetWindowUpdate. Neither reader
// callbacks nor packet writers access this diagnostic state.
var rxMode = os.Getenv("XCLI_CREDIT_RX")

type rxObservation struct {
    initial, late, deep, largest, trigger, promoted, low, samples, minimum protocol.ByteCount
    recorded bool
}

func (c *streamFlowController) observeCredit(offset protocol.ByteCount) {
    t := &c.rx
    if t.recorded { return }
    if t.initial == 0 {
        t.initial = c.receiveWindowSize
        t.minimum = t.initial
    }
    if offset < c.highestReceived {
        behind := c.highestReceived-offset
        t.late++
        t.largest = max(t.largest, behind)
        if behind >= 128<<10 {
            t.deep++
            if t.trigger == 0 { t.trigger = c.highestReceived }
        }
    }
    if offset <= c.highestReceived || offset > c.receiveWindow { return }
    remaining := c.receiveWindow-offset
    t.samples++
    t.minimum = min(t.minimum, remaining)
    if remaining < 64<<10 { t.low++ }
    if offset >= 64<<20 {
        t.recorded = true
        f, err := os.OpenFile("credit.trace", os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0600)
        if err != nil { panic(err) }
        _, err = fmt.Fprintln(f, t.initial, t.samples, t.low, t.minimum, t.late, t.deep, t.largest,
            t.trigger, t.promoted, c.receiveWindowSize)
        if err != nil { panic(err) }
        if err := f.Close(); err != nil { panic(err) }
    }
}

// Called under the flow-controller lock. Do not revoke published credit,
// exceed the configured maximum, or bypass connection-level flow control.
func (c *streamFlowController) grantCredit() {
    if rxMode != "adaptive" || c.rx.trigger == 0 || c.rx.promoted != 0 ||
        c.receiveWindowSize != 704<<10 || c.maxReceiveWindowSize != 2048<<10 ||
        !c.hasWindowUpdate() { return }
    c.rx.promoted = c.highestReceived
    c.receiveWindowSize = c.maxReceiveWindowSize
}
