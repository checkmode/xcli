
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

type groupReserve struct {
    mu sync.Mutex
    slots [4]singleReserve
    budget groupBudget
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
        if time.Now().Before(ready.expires) && idleSocket(conn, false) { break }
        conn.Close()
        conn = nil
        markReserve('S')
    }
    if groupMode == "observed" {
        limit = g.budget.observe(time.Now(), conn != nil)
    }
    if conn == nil { markReserve('M') } else { markReserve('H') }
    if free != nil && active < limit {
        free.filling = true
        go free.fill(dialer, dest, mode)
    }
    return conn
}
