
// Last observed delivery while RTT was inflated. A large step is allowed
// only when acknowledgements actually clear that bottleneck. The ordinary
// additive probe still runs when no evidence of recovery exists.
func (d *boundedControl) allowJump(delivered congestion.ByteCount) bool {
    return d.blocked > 0 && delivered >= d.blocked*11/10 && delivered >= d.rate*95/100
}

func (d *boundedControl) decision(before, delivered congestion.ByteCount, base, delay time.Duration, jumped bool) {
    if d.meter == nil || d.meter.index >= 150 { return }
    stamp := time.Now().UnixNano()
    f,err := os.OpenFile("decisions.trace", os.O_CREATE|os.O_WRONLY|os.O_APPEND,0600)
    if err!=nil { panic(err) }
    flag := 0
    if jumped { flag=1 }
    if _,err=fmt.Fprintln(f,stamp,int64(base),int64(delay),delivered,before,d.rate,d.blocked,flag); err!=nil { panic(err) }
    if err=f.Close(); err!=nil { panic(err) }
}
