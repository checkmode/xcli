
// Each occupied slot was requested by an actual dial. Hits choose the
// earliest deadline and replace only that socket. No periodic refill.
type windowReserve struct {
    mu sync.Mutex
    slots [4]singleReserve
}

func (w *windowReserve) take(dialer internet.Dialer, dest net.Destination, mode string) stat.Connection {
    w.mu.Lock()
    defer w.mu.Unlock()
    var chosen *singleReserve
    var oldest time.Time
    for i := range w.slots {
        slot := &w.slots[i]
        slot.mu.Lock()
        if slot.spare != nil && (oldest.IsZero() || slot.expires.Before(oldest)) {
            chosen = slot
            oldest = slot.expires
        } else if chosen == nil && !slot.filling {
            chosen = slot
        }
        slot.mu.Unlock()
    }
    if chosen == nil {
        markReserve('M')
        return nil
    }
    return chosen.take(dialer, dest, mode)
}
