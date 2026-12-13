
// Per connection, only enabled in the isolated trial. Do not infer capacity
// from tiny application-limited ACK bursts or count idle time as delivery.
type deliveryControl struct {
    rate, delivered congestion.ByteCount
    start, last time.Duration
}

func (d *deliveryControl) observe(now, base, smooth time.Duration, ceiling congestion.ByteCount, packets []congestion.AckedPacketInfo) {
    if base <= 0 || smooth <= 0 || len(packets) == 0 { return }
    interval := max(80*time.Millisecond, 2*base)
    if d.last == 0 || now < d.last || now-d.last > 3*interval {
        d.start, d.delivered = now, 0
    }
    d.last = now
    for _, p := range packets { d.delivered += p.BytesAcked }
    elapsed := now-d.start
    if elapsed < interval { return }
    defer func() { d.start, d.delivered = now, 0 }()
    if d.delivered < 16*1024 { return }
    delivered := congestion.ByteCount(float64(d.delivered) / elapsed.Seconds())
    delay := smooth-base
    switch {
    case delay > max(8*time.Millisecond, base/5):
        // Drain the backlog but limit damage from a single delayed ACK batch.
        d.rate = max(ceiling/10, d.rate*55/100, min(d.rate*92/100, delivered*94/100))
    case delay < max(3*time.Millisecond, base/12) && delivered >= d.rate*7/10:
        d.rate = min(ceiling, d.rate+d.rate/16)
    }
}
