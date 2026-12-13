
// Only the first arrival in a short group updates the demand estimate.
// In particular, four simultaneous dials are not four successive signs
// of sustained demand. The caller holds the outbound's mutex.
type groupBudget struct {
    start time.Time
    quiet int
    limit int
}

func (b *groupBudget) update(now time.Time) int {
    if b.start.IsZero() {
        b.start, b.limit = now, 1
        return b.limit
    }
    gap := now.Sub(b.start)
    if gap < 100*time.Millisecond {
        return b.limit
    }
    b.start = now
    if gap < time.Second {
        b.quiet, b.limit = 0, 4
    } else if b.quiet == 0 {
        b.quiet, b.limit = 1, 1
    } else {
        b.limit = 0
    }
    return b.limit
}

// The expiry clock starts after setup. A successful checkout proves
// the last fill was useful even if arrivals are a full second apart.
// Let the very first group replace up to one socket per actual request.
// After that, use the same cooldown as adaptive on misses.
func (b *groupBudget) observe(now time.Time, hit bool) int {
    first := b.start.IsZero()
    b.update(now)
    if first || hit {
        b.limit, b.quiet = 4, 0
    }
    return b.limit
}

// A dead socket still inside its lease proves demand arrived on time.
// Permit one full refill after that event. A second failure without
// a successful checkout suspends preparation for two seconds.
type recoveryBudget struct {
    start time.Time
    limit int
    retry bool
    resume time.Time
}

func (b *recoveryBudget) admit(now time.Time, hit, closed bool) int {
    if !b.resume.IsZero() {
        if !hit {
            gap := now.Sub(b.start)
            if gap >= 100*time.Millisecond { b.start = now }
            if now.Before(b.resume) { return 0 }
            // Admit a single probe after cooldown. A dead probe starts
            // another cooldown. A successful checkout reopens the budget.
            if closed {
                b.resume = now.Add(2*time.Second)
                b.limit = 0
                return 0
            }
            // All arrivals in one group share a single admission decision.
            if gap >= 100*time.Millisecond {
                b.limit = 0
                if gap < 1100*time.Millisecond { b.limit = 1 }
            }
            return b.limit
        }
        *b = recoveryBudget{}
    }
    first := b.start.IsZero()
    gap := now.Sub(b.start)
    if first || gap >= 100*time.Millisecond {
        b.start = now
        if first || gap < time.Second {
            b.limit = 4
        } else {
            // At the expiry boundary allow one exploratory fill for
            // clock jitter and setup time. Never extend the socket TTL.
            b.limit = 0
            if gap < 1100*time.Millisecond { b.limit = 1 }
            if !closed { b.retry = false }
        }
    }
    if hit {
        b.limit, b.retry = 4, false
    } else if closed {
        if b.retry {
            b.limit = 0
            b.resume = now.Add(2*time.Second)
        } else {
            b.limit, b.retry = 4, true
        }
    }
    return b.limit
}

// A dead idle socket followed by a successful checkout is evidence
// of intermittent loss. Allow one additional spare on a busy route.
// No timer dials, no refill on a miss and no cross-route state.
type spareBudget struct {
    until time.Time
    last time.Time
}

func (b *spareBudget) allow(now time.Time, closed, hit bool) bool {
    busy := !b.last.IsZero() && now.Sub(b.last) < 500*time.Millisecond
    b.last = now
    if !busy { b.until = time.Time{} }
    if closed { b.until = now.Add(2*time.Second) }
    return busy && hit && now.Before(b.until)
}

type groupReserve struct {
    guard spareBudget
    mu sync.Mutex
    slots [4]singleReserve
    budget groupBudget
    recovery recoveryBudget
    second secondArrival
    pending *pendingFill
    lastSetup time.Duration
    cadence burstHistory
    forecast burstForecast
}

var groupMode = os.Getenv("XCLI_RESERVE_GROUP")

func (g *groupReserve) take(dialer internet.Dialer, dest net.Destination, mode string) stat.Connection {
    g.mu.Lock()
    defer g.mu.Unlock()
    limit := len(g.slots)
    switch groupMode {
    case "single":
        limit = 1
    case "adaptive":
        limit = g.budget.update(time.Now())
    }
    // Fills and expiry each lock just their own slot. Lock in index order
    // for a consistent capacity decision, never during a background dial.
    var free *singleReserve
    active := 0
    for i := range g.slots {
        s := &g.slots[i]
        s.mu.Lock()
        defer s.mu.Unlock()
        if s.spare != nil || s.filling {
            active++
        } else if free == nil {
            free = s
        }
    }
    var conn stat.Connection
    closed := false
    for {
        var ready *singleReserve
        for i := range g.slots {
            s := &g.slots[i]
            if s.spare != nil && (ready == nil || s.expires.Before(ready.expires)) {
                ready = s
            }
        }
        if ready == nil { break }
        ready.timer.Stop()
        conn, ready.spare = ready.spare, nil
        free = ready
        active--
        if time.Now().Before(ready.expires) {
            if idleSocket(conn, false) { break }
            closed = true
        }
        conn.Close()
        conn = nil
        markReserve('S')
    }
    if groupMode == "observed" {
        limit = g.budget.observe(time.Now(), conn != nil)
    } else if groupMode == "rebound" {
        limit = g.second.admit(&g.recovery, time.Now(), conn != nil, closed)
    } else if groupMode == "cadence" || groupMode == "forecast" || groupMode == "center" || groupMode == "follow" {
        limit = g.cadence.admit(&g.recovery, time.Now(), g.lastSetup, conn != nil, closed)
    } else if groupMode == "recovery" || groupMode == "join" || groupMode == "guard" {
        limit = g.recovery.admit(time.Now(), conn != nil, closed)
    }
    if groupMode == "guard" && g.guard.allow(time.Now(), closed, conn != nil) && active == 0 && limit >= 2 {
        for i := range g.slots {
            extra := &g.slots[i]
            if extra != free && !extra.filling && extra.spare == nil {
                extra.filling = true
                active++
                go extra.fill(dialer, dest, mode)
                break
            }
        }
    }
    if groupMode == "forecast" || groupMode == "center" {
        g.scheduleForecast(dialer, dest, mode, conn != nil, closed)
    }
    if conn == nil { markReserve('M') } else { markReserve('H') }
    if free != nil && active < limit {
        free.filling = true
        if (groupMode == "join" || groupMode == "cadence" || groupMode == "forecast" || groupMode == "center" || groupMode == "follow") && g.pending == nil {
            pending := &pendingFill{started: time.Now(), done: make(chan struct{})}
            g.pending = pending
            go func() {
                free.fill(dialer, dest, mode)
                elapsed := time.Since(pending.started)
                g.mu.Lock()
                free.mu.Lock()
                g.lastSetup = 0
                if free.spare != nil { g.lastSetup = elapsed }
                free.mu.Unlock()
                g.pending = nil
                close(pending.done)
                g.mu.Unlock()
            }()
        } else {
            go free.fill(dialer, dest, mode)
        }
    }
    return conn
}

// A second request within the first group after a long idle period
// allows one refill. Leave the normal admission and failure state intact.
type secondArrival struct {
    pending time.Time
}

func (s *secondArrival) admit(b *recoveryBudget, now time.Time, hit, closed bool) int {
    previous := b.start
    cooling := !b.resume.IsZero()
    limit := b.admit(now, hit, closed)
    pending := s.pending
    s.pending = time.Time{}
    if cooling || b.retry || !b.resume.IsZero() || limit != 0 || hit || closed {
        return limit
    }
    if !previous.IsZero() && now.Sub(previous) >= 1100*time.Millisecond {
        s.pending = now
    } else if !pending.IsZero() && !now.Before(pending) && now.Sub(pending) < 100*time.Millisecond {
        return 1
    }
    return limit
}

// A single waiter may follow an existing setup near its expected finish.
// Completion only wakes the waiter. Normal checkout still owns the socket,
// validates its lease and transfers it to at most one caller.
type pendingFill struct {
    started time.Time
    done chan struct{}
    claimed bool
}

func (g *groupReserve) pendingWait(now time.Time) (<-chan struct{}, time.Duration) {
    g.mu.Lock()
    defer g.mu.Unlock()
    p, setup := g.pending, g.lastSetup
    if p == nil || p.claimed || setup <= 0 || g.recovery.retry || !g.recovery.resume.IsZero() {
        return nil, 0
    }
    age := now.Sub(p.started)
    budget := min(setup/3, 30*time.Millisecond)
    if age < setup-budget || age >= setup { return nil, 0 }
    for i := range g.slots {
        slot := &g.slots[i]
        slot.mu.Lock()
        ready := slot.spare != nil
        slot.mu.Unlock()
        if ready { return nil, 0 }
    }
    p.claimed = true
    return p.done, budget
}

func (g *groupReserve) waitPending(ctx context.Context) {
    if ctx.Err() != nil { return }
    done, budget := g.pendingWait(time.Now())
    if done == nil { return }
    timer := time.NewTimer(budget)
    defer timer.Stop()
    select {
    case <-done:
    case <-timer.C:
    case <-ctx.Done():
    }
}

// Learn one idle gap that preceded a useful follow-up. Consume that
// prediction on the next matching gap even if no second request arrives.
// Only an actual outbound request can initiate a fill.
type burstHistory struct {
    last, learnedAt, deferredFrom time.Time
    pendingGap, learnedGap time.Duration
}

func (h *burstHistory) admit(b *recoveryBudget, now time.Time, setup time.Duration, hit, closed bool) int {
    cooling := b.retry || !b.resume.IsZero()
    limit := b.admit(now, hit, closed)
    if cooling || closed || setup <= 0 || now.Before(h.last) {
        *h = burstHistory{}
        return limit
    }
    gap := now.Sub(h.last)
    pending := h.pendingGap
    h.last, h.pendingGap = now, 0
    // Follow gives an early second arrival one more observation.
    // Measure from the burst head, never extend the one-second horizon.
    from := h.deferredFrom
    h.deferredFrom = time.Time{}
    if pending > 0 {
        age := gap
        if !from.IsZero() { age = now.Sub(from) }
        earliest := setup-min(setup/3, 30*time.Millisecond)
        if age >= earliest && age < time.Second {
            h.learnedAt, h.learnedGap = now, pending
        } else if groupMode == "follow" && from.IsZero() && age < earliest && age < time.Second {
            h.pendingGap, h.deferredFrom = pending, now.Add(-gap)
        }
    }
    if gap < 1100*time.Millisecond || gap > time.Minute { return limit }
    h.pendingGap = gap
    if limit != 0 || hit || h.learnedGap == 0 || now.Sub(h.learnedAt) > 2*time.Minute {
        return limit
    }
    margin := h.learnedGap/5
    if gap < h.learnedGap-margin || gap > h.learnedGap+margin { return limit }
    h.learnedGap = 0
    return 1
}

// A burst has to demonstrate repeated successful demand. Learn two
// similar idle intervals before spending one unauthenticated dial.
// Cancel on intervening requests. No periodic wakeup or timer retry.
type burstForecast struct {
    last time.Time
    gap time.Duration
    history [4]time.Duration
    hits int
    stable bool
    timer *time.Timer
}

// Cover the last four qualified idle intervals with a single lease.
// Centering minimizes the largest observed arrival error. Leave at
// least 100 ms at either edge for setup and scheduling variance.
func (f *burstForecast) center(elapsed time.Duration) {
    f.stable = false
    if elapsed < 3*time.Second || f.hits < 8 {
        f.history = [4]time.Duration{}
        return
    }
    copy(f.history[1:], f.history[:3])
    f.history[0] = elapsed
    if f.history[1] == 0 { return }
    low, high := elapsed, elapsed
    for _, gap := range f.history[1:] {
        if gap == 0 { break }
        low, high = min(low, gap), max(high, gap)
    }
    if high-low > 800*time.Millisecond { return }
    f.gap, f.stable = low+(high-low)/2, true
}

func (f *burstForecast) observe(now time.Time, setup time.Duration, hit, failed bool) time.Duration {
    if f.timer != nil {
        f.timer.Stop()
        f.timer = nil
    }
    elapsed := now.Sub(f.last)
    if failed || elapsed < 0 || elapsed > time.Minute {
        *f = burstForecast{last: now}
        return 0
    }
    f.last = now
    if elapsed >= time.Second {
        if groupMode == "center" {
            f.center(elapsed)
        } else {
            f.stable = elapsed >= 3*time.Second && f.hits >= 8 &&
                elapsed >= f.gap-400*time.Millisecond && elapsed <= f.gap+400*time.Millisecond
            f.gap = elapsed
        }
        f.hits = 0
    }
    if hit && f.hits < 8 { f.hits++ }
    if !f.stable || !hit || f.hits < 8 || setup <= 0 || setup > 250*time.Millisecond {
        return 0
    }
    // Center the expected arrival inside the ordinary one-second lease.
    return f.gap-setup-500*time.Millisecond
}

// Called with group and slot locks held. The timer owns no request
// context, credentials or application data. Only the synthetic exit
// is dialed. Recheck all slots and the timer identity before dialing.
func (g *groupReserve) scheduleForecast(dialer internet.Dialer, dest net.Destination, mode string, hit, closed bool) {
    delay := g.forecast.observe(time.Now(), g.lastSetup, hit,
        closed || mode != "warm" || g.recovery.retry || !g.recovery.resume.IsZero())
    if delay <= 0 { return }
    var timer *time.Timer
    timer = time.AfterFunc(delay, func() {
        g.mu.Lock()
        defer g.mu.Unlock()
        if g.forecast.timer != timer { return }
        g.forecast.timer = nil
        if g.pending != nil || g.recovery.retry || !g.recovery.resume.IsZero() { return }
        for i := range g.slots {
            s := &g.slots[i]
            s.mu.Lock()
            defer s.mu.Unlock()
            if s.filling || s.spare != nil { return }
        }
        s := &g.slots[0]
        s.filling = true
        go s.fill(dialer, dest, mode)
    })
    g.forecast.timer = timer
}
