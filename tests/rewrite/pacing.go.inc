
// Per connection, only enabled in the isolated trial. Do not infer capacity
// from tiny application-limited ACK bursts or count idle time as delivery.
type deliveryControl struct {
    flightOnly, rapid, pulse, balance, catchup bool
    progress congestion.ByteCount
    bulkAt time.Duration
    clean, compensate, carry, stalled bool
    allowance, until, idleAt time.Duration
    rate, delivered congestion.ByteCount
    start, last time.Duration
}

// Express unused nominal pacing time as duration at a 25% premium.
// The deadline is checked on sends as well as ACKs, including after silence.
func (d *deliveryControl) expire(now time.Duration, ceiling congestion.ByteCount) {
    if d.idleAt != 0 && now >= d.idleAt {
        d.cancel(ceiling)
        d.idleAt = 0
        return
    }
    if d.until != 0 && now >= d.until {
        d.until = 0
        d.rate = min(d.rate, ceiling)
        d.clean = false
    }
}

func (d *deliveryControl) cancel(ceiling congestion.ByteCount) {
    d.allowance, d.until, d.stalled = 0, 0, false
    d.rate = min(d.rate, ceiling)
    d.clean = false
}

func (d *deliveryControl) observe(now, base, smooth time.Duration, ceiling congestion.ByteCount, packets []congestion.AckedPacketInfo) {
    if base <= 0 || smooth <= 0 || len(packets) == 0 { return }
    interval := max(80*time.Millisecond, 2*base)
    if d.compensate {
        d.expire(now, ceiling)
        d.idleAt = now+3*interval
    }
    if d.last == 0 || now < d.last || now-d.last > 3*interval {
        if d.compensate { d.cancel(ceiling) }
        d.start, d.delivered, d.clean = now, 0, false
    }
    d.last = now
    for _, p := range packets { d.delivered += p.BytesAcked }
    elapsed := now-d.start
    // A recent clean delivery sample permits one-RTT feedback while
    // recovering. Keep the full window for any queueing or thin sample.
    window := interval
    if d.pulse && d.clean && d.rate < ceiling && smooth-base < max(time.Millisecond, base/24) {
        short := interval/2
        if elapsed >= short && d.delivered >= 16*1024 &&
            float64(d.delivered) >= float64(d.rate)*elapsed.Seconds()*0.9 {
            window = short
        }
    }
    if elapsed < window { return }
    defer func() { d.start, d.delivered = now, 0 }()
    previous := d.clean
    d.clean = false
    if d.delivered < 16*1024 {
        if d.compensate { d.cancel(ceiling) }
        return
    }
    delivered := congestion.ByteCount(float64(d.delivered) / elapsed.Seconds())
    delay := smooth-base
    if d.compensate {
        loaded := delivered >= d.rate*7/10
        // A single thin ACK interval can be a stall in a busy transfer.
        // Never earn time on that sample, or prolong an active premium.
        if !loaded && d.carry && !d.stalled && d.until == 0 && elapsed <= 2*interval {
            d.stalled = true
        } else if !loaded || elapsed > 2*interval {
            d.cancel(ceiling)
        } else if d.rate < ceiling {
            saved := time.Duration(float64(elapsed) * (1-float64(d.rate)/float64(ceiling)))
            d.allowance = min(4*time.Second, d.allowance+4*saved)
        }
        if loaded { d.stalled = false }
        if d.until != 0 {
            if loaded && delay < max(3*time.Millisecond, base/12) { return }
            d.cancel(ceiling)
        }
    }
    if d.catchup {
        if now < d.bulkAt || now-d.bulkAt > 3*interval { d.progress = 0 }
        d.bulkAt = now
        d.progress += d.delivered
    }
    if d.balance {
        defer func() {
            d.rate = labPair.mix(d, now, interval, ceiling, d.rate)
        }()
    }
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
        if d.compensate && previous && d.clean && d.rate == ceiling && d.allowance >= interval {
            d.rate = ceiling + ceiling/4
            d.until, d.allowance = now+d.allowance, 0
        }
    }
}

// Exactly one known bottleneck per disposable fixture process. Exchange
// rate proposals only at sample boundaries. No cross-sender field reads.
type proposal struct {
    sender *deliveryControl
    at time.Duration
    ceiling, rate, progress congestion.ByteCount
}

type pairBudget struct {
    mu sync.Mutex
    slots [2]proposal
}

var labPair pairBudget

func (p *pairBudget) mix(sender *deliveryControl, now, interval time.Duration, ceiling, rate congestion.ByteCount) congestion.ByteCount {
    p.mu.Lock()
    defer p.mu.Unlock()
    index := -1
    for i, v := range p.slots {
        if v.sender == sender {
            index = i
            break
        }
        if v.sender == nil || now-v.at > 2*interval { index = i }
    }
    if index < 0 { return rate }
    p.slots[index] = proposal{sender, now, ceiling, rate, sender.progress}
    other := p.slots[1-index]
    if other.sender == nil || other.ceiling != ceiling || now < other.at || now-other.at > 2*interval {
        return rate
    }
    mid := rate + (other.rate-rate)/2
    if !sender.catchup { return mid }
    // Close the ACK byte gap over roughly two seconds at equal load.
    // Neither sender can borrow more than 12.5% of the midpoint.
    limit := min(mid/8, ceiling-mid, mid-ceiling/10)
    shift := (other.progress-sender.progress)/4
    return mid + max(-limit, min(limit, shift))
}
