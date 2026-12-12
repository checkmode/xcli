
// One two-bit saturating counter for each previous gap class. Optimistic
// initial state. A counter predicts whether the next dial will arrive
// before expiry. The outbound owns all state and serializes access.
type reserveDemand struct {
    last time.Time
    gaps int
    previous int
    score [2]uint8
}

var demandMode = os.Getenv("XCLI_RESERVE_DEMAND")

func (d *reserveDemand) allow(now time.Time, hit bool) bool {
    first := d.last.IsZero()
    short := hit || (!first && now.Sub(d.last) < time.Second)
    d.last = now
    switch demandMode {
    case "predict":
        if first {
            d.score = [2]uint8{3, 3}
            return true
        }
        s := &d.score[d.previous]
        d.previous = 0
        if short {
            if *s < 3 { *s++ }
            d.previous = 1
        } else if *s > 0 {
            *s--
        }
        return d.score[d.previous] >= 2
    case "strict":
        return short
    case "adaptive":
        if short {
            d.gaps = 0
        } else if !first && d.gaps < 2 {
            d.gaps++
        }
        return d.gaps < 2
    default:
        return true
    }
}
