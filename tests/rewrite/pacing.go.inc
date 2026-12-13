
// Per connection, only enabled in the isolated trial. Do not infer capacity
// from tiny application-limited ACK bursts or count idle time as delivery.
type deliveryControl struct {
    flightOnly, rapid bool
    clean bool
    rate, delivered congestion.ByteCount
    start, last time.Duration
}

func (d *deliveryControl) observe(now, base, smooth time.Duration, ceiling congestion.ByteCount, packets []congestion.AckedPacketInfo) {
    if base <= 0 || smooth <= 0 || len(packets) == 0 { return }
    interval := max(80*time.Millisecond, 2*base)
    if d.last == 0 || now < d.last || now-d.last > 3*interval {
        d.start, d.delivered, d.clean = now, 0, false
    }
    d.last = now
    for _, p := range packets { d.delivered += p.BytesAcked }
    elapsed := now-d.start
    if elapsed < interval { return }
    defer func() { d.start, d.delivered = now, 0 }()
    previous := d.clean
    d.clean = false
    if d.delivered < 16*1024 { return }
    delivered := congestion.ByteCount(float64(d.delivered) / elapsed.Seconds())
    delay := smooth-base
    switch {
    case delay > max(8*time.Millisecond, base/5):
        // Drain the backlog but limit damage from a single delayed ACK batch.
        d.rate = max(ceiling/10, d.rate*55/100, min(d.rate*92/100, delivered*94/100))
    case delay < max(3*time.Millisecond, base/12) && delivered >= d.rate*7/10:
        // Probe faster only after two loaded samples with minimal queueing.
        d.clean = d.rapid && delay < max(time.Millisecond, base/24) && delivered >= d.rate*9/10
        step := d.rate/16
        if previous && d.clean { step = d.rate/4 }
        d.rate = min(ceiling, d.rate+step)
    }
}
