
// Per-connection state. The QUIC sender serializes these callbacks.
type boundedControl struct {
    rate, delivered congestion.ByteCount
    start, last, sentAt, bank time.Duration
    clean, boost bool
}

func (b *BrutalSender) Bounded() bool { return b.bounded != nil }

func canBound(bps uint64, disableLossCompensation bool) bool {
    return !disableLossCompensation && bps > 0 && bps <= 1<<50
}

// A scoped value is deliberately distinct from "bounded": older builds
// and malformed selectors fall back to stock rather than opting in globally.
func NewPortSender(bps uint64, disableLossCompensation bool, port int) *BrutalSender {
    b := NewInboundSender(bps, disableLossCompensation)
    if b.bounded == nil && port > 0 && port <= 65535 && canBound(bps, disableLossCompensation) &&
        os.Getenv("XCLI_HY2_PACING") == "bounded-port:"+strconv.Itoa(port) {
        b.bounded = &boundedControl{rate: b.bps}
    }
    return b
}

func NewInboundSender(bps uint64, disableLossCompensation bool) *BrutalSender {
    b := NewBrutalSender(bps, disableLossCompensation)
    if os.Getenv("XCLI_HY2_PACING") == "bounded" && canBound(bps, disableLossCompensation) {
        b.bounded = &boundedControl{rate:b.bps}
    }
    return b
}

func (d *boundedControl) target(limit congestion.ByteCount) congestion.ByteCount {
    if d.boost { return limit+limit/4 }
    return d.rate
}

func (d *boundedControl) observe(now, base, smooth time.Duration, limit congestion.ByteCount, packets []congestion.AckedPacketInfo) {
    if base <= 0 || smooth <= 0 || len(packets) == 0 { return }
    interval := max(80*time.Millisecond, 2*base)
    if d.last == 0 || now < d.last || now-d.last > 3*interval {
        *d = boundedControl{rate:d.rate, start:now, sentAt:d.sentAt}
    }
    d.last = now
    for _, p := range packets { d.delivered += p.BytesAcked }
    elapsed := now-d.start
    if elapsed < interval { return }
    previous := d.clean
    d.clean, d.boost = false, false
    total := d.delivered
    d.start, d.delivered = now, 0
    if total < 16*1024 { return }
    delivered := congestion.ByteCount(float64(total)/elapsed.Seconds())
    delay := smooth-base
    switch {
    case delay > max(8*time.Millisecond, base/5):
        d.rate = max(limit/10, d.rate*55/100, min(d.rate*92/100, delivered*94/100))
    case delay < max(3*time.Millisecond, base/12) && delivered >= d.rate*7/10:
        d.clean = delay < max(time.Millisecond, base/24) && delivered >= d.rate*9/10
        step := d.rate/16
        if previous && d.clean { step = d.rate/4 }
        d.rate = min(limit, d.rate+step)
        d.boost = previous && d.clean && d.rate == limit && d.bank >= interval/4
    }
}

// Bank nominal sending time only during sustained traffic. Charge
// retransmissions too. The pacing premium never expands the flight cap.
func (d *boundedControl) charge(now time.Duration, size, limit congestion.ByteCount) {
    gap := now-d.sentAt
    d.sentAt = now
    if gap < 0 || gap > 240*time.Millisecond {
        d.bank, d.boost = 0, false
        return
    }
    if d.rate >= limit && !d.boost { return }
    if gap > 10*time.Millisecond { gap = 0 }
    cost := time.Duration((size*1e9+limit-1)/limit)
    d.bank = max(0, min(time.Second,d.bank+gap-cost))
    if d.bank == 0 { d.boost = false }
}
