
// A single unused socket can cross one quiet interval after sustained
// demand. An isolated hit after a pause only earns the normal short TTL.
type burstHistory struct {
    last time.Time
    closeGaps int
}

func (h *burstHistory) observe(now time.Time) {
    if h.last.IsZero() || now.Sub(h.last) >= time.Second {
        h.closeGaps = 0
    } else if h.closeGaps < 3 {
        h.closeGaps++
    }
    h.last = now
}

func (h *burstHistory) lifetime() time.Duration {
    if h.closeGaps >= 3 { return 4*time.Second }
    return time.Second
}
