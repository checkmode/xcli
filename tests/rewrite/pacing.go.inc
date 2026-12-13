
// Per connection, only enabled in the isolated trial. Do not infer capacity
// from tiny application-limited ACK bursts or count idle time as delivery.
type deliveryControl struct {
    flightOnly, rapid, pulse, balance, catchup bool
    ledger, boost, bounded, slope bool
    trim, lease, revoke, sampleFlight bool
    lastFlight time.Duration
    acknowledged congestion.ByteCount
    startDelay time.Duration
    bank, sentAt time.Duration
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
    // Revoke the premium on the first congested ACK, without waiting
    // for the rate estimator. Require two clean intervals to renew.
    if d.revoke && smooth-base >= max(3*time.Millisecond, base/12) {
        d.boost, d.clean = false, false
    }
    if d.compensate {
        d.expire(now, ceiling)
        d.idleAt = now+3*interval
    }
    if d.last == 0 || now < d.last || now-d.last > 3*interval {
        if d.compensate { d.cancel(ceiling) }
        d.startDelay = smooth-base
        d.start, d.delivered, d.clean = now, 0, false
        if d.ledger { d.bank, d.boost = 0, false }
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
    // React one RTT earlier to a growing queue. A falling or stable
    // delay, sparse ACKs and all increases still use the full window.
    if d.slope && elapsed >= interval/2 && d.delivered >= 16*1024 &&
        smooth-base > max(8*time.Millisecond, base/5) &&
        smooth-base-d.startDelay >= max(3*time.Millisecond, base/10) {
        window = interval/2
    }
    if elapsed < window { return }
    d.startDelay = smooth-base
    defer func() { d.start, d.delivered = now, 0 }()
    if d.ledger { d.boost = false }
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
        if d.ledger && previous && d.clean && d.rate == ceiling && d.bank >= interval/4 {
            d.boost = true
        }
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

// Account in nominal transmission time. Charge actual QUIC sends, including
// retransmissions. Keep saved time across a further rate cut, but never
// earn it across a long send gap or from an application-limited trickle.
func (d *deliveryControl) charge(now time.Duration, size, ceiling congestion.ByteCount) {
    gap := now-d.sentAt
    d.sentAt = now
    if gap < 0 || gap > 240*time.Millisecond {
        d.bank, d.boost = 0, false
        return
    }
    if gap > 10*time.Millisecond || (d.rate >= ceiling && !d.boost) {
        gap = 0
    }
    if d.rate >= ceiling && !d.boost { return }
    cost := time.Duration((size*1e9+ceiling-1)/ceiling)
    d.bank = max(0, min(time.Second, d.bank+gap-cost))
    if d.bank == 0 { d.boost = false }
}

func (d *deliveryControl) target(ceiling congestion.ByteCount) congestion.ByteCount {
    if d.boost { return ceiling+ceiling/4 }
    return d.rate
}

// During recovery a 25% pacing premium already consumes the 25% flight
// headroom. Avoid multiplying both factors in the bounded variant.
func (d *deliveryControl) flightRate(ceiling congestion.ByteCount) congestion.ByteCount {
    if d.bounded { return d.rate }
    return d.target(ceiling)
}

// Optional synthetic fixture telemetry. Sample on sends, keeping aggregate
// byte counts even when one interval contains multiple target changes.
type sendTrace struct {
    start, last time.Duration
    bytes, premium, peak congestion.ByteCount
}

func (t *sendTrace) record(b *BrutalSender, now time.Duration, size congestion.ByteCount) {
    if t.start == 0 { t.start = now }
    if now-t.start > 17*time.Second { return }
    rate := congestion.ByteCount(float64(b.bps)/b.ackRate)
    saved := time.Duration(0)
    if b.trial != nil {
        rate = b.trial.target(b.bps)
        saved = b.trial.bank
    }
    t.bytes += size
    if rate > b.bps { t.premium += size }
    t.peak = max(t.peak, rate)
    if t.last != 0 && now-t.last < 100*time.Millisecond { return }
    t.last = now
    stamp := time.Now().UnixNano()
    f, err := os.OpenFile("sender.trace", os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0600)
    if err != nil { panic(err) }
    _, err = fmt.Fprintln(f, stamp, t.bytes, t.premium, t.peak, rate, saved.Nanoseconds())
    if err != nil { panic(err) }
    if err := f.Close(); err != nil { panic(err) }
    t.peak = 0
}

// Limit the extra outstanding data to two milliseconds of the current
// delivery estimate. Keep the original fraction on short-RTT paths.
func (d *deliveryControl) flightWindow(ceiling congestion.ByteCount, base time.Duration) congestion.ByteCount {
    span := base.Seconds()*1.25
    if d.trim && !(d.lease && d.boost && d.bank > 0) {
        span = min(span, base.Seconds()+0.002)
    }
    return congestion.ByteCount(float64(d.flightRate(ceiling))*span)
}

// Only the bulk sender crosses this threshold in the two-user fixture.
// Sample on ACK callbacks. A quiet interval has no synthetic samples.
func (d *deliveryControl) snapshot(b *BrutalSender, now time.Duration, prior congestion.ByteCount, packets []congestion.AckedPacketInfo) {
    for _, p := range packets { d.acknowledged += p.BytesAcked }
    if d.acknowledged < 1024*1024 || now-d.lastFlight < 5*time.Millisecond { return }
    d.lastFlight = now
    stamp := time.Now().UnixNano()
    f, err := os.OpenFile("flight.trace", os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0600)
    if err != nil { panic(err) }
    _, err = fmt.Fprintln(f, stamp, d.acknowledged, prior, b.GetCongestionWindow(), d.rate,
        b.rttStats.MinRTT().Nanoseconds(), b.rttStats.SmoothedRTT().Nanoseconds(),
        d.target(b.bps), d.bank.Nanoseconds())
    if err != nil { panic(err) }
    if err := f.Close(); err != nil { panic(err) }
}
