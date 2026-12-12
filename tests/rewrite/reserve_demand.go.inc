
// Called under the singleReserve lock. A hit or closely spaced request
// immediately re-enables preparation. No per-target or user history.
type reserveDemand struct {
    last time.Time
    gaps int
}

var demandMode = os.Getenv("XCLI_RESERVE_DEMAND")

func (d *reserveDemand) allow(now time.Time, hit bool) bool {
    if demandMode != "adaptive" && demandMode != "strict" { return true }
    first := d.last.IsZero()
    gap := now.Sub(d.last)
    d.last = now
    if hit || (!first && gap < time.Second) {
        d.gaps = 0
        return true
    }
    if !first && d.gaps < 2 { d.gaps++ }
    return demandMode == "adaptive" && d.gaps < 2
}
