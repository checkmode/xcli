
// One small increase for one minimum RTT. Leave the flight window alone.
// A new rise requires a delivery sample after the probe has ended.
type ratePulse struct {
    start, duration, stopped time.Duration
    extra, sent congestion.ByteCount
}

func (p *ratePulse) account(now time.Duration, size congestion.ByteCount) {
    if p.extra==0 || p.stopped!=0 { return }
    p.sent += size
    if now-p.start >= p.duration { p.stopped=now }
}

func (d *boundedControl) measurePulse(now,base,delay time.Duration, delivered,limit congestion.ByteCount) bool {
    p:=d.pulse
    d.pulse=ratePulse{}
    if p.extra==0 || p.stopped==0 || now-p.start<2*p.duration { return false }
    return delay<max(2*time.Millisecond,base/24) && delivered>=d.rate*102/100 && d.rate<limit
}

func (d *boundedControl) beginPulse(now,base time.Duration, limit congestion.ByteCount) {
    if !d.probing || base<5*time.Millisecond || base>250*time.Millisecond || d.rate>=limit*2/3 { return }
    extra:=min(d.rate/8,congestion.ByteCount(16384*1e9/int64(base)),d.rate*congestion.ByteCount(4*time.Millisecond)/congestion.ByteCount(base))
    if extra>0 { d.pulse=ratePulse{start:now,duration:base,extra:extra} }
}

func (d *boundedControl) logPulse(now,base,delay time.Duration, delivered,before congestion.ByteCount, p ratePulse, accepted bool) {
    if d.meter==nil || d.meter.index>=150 { return }
    stamp:=time.Now().UnixNano()
    f,err:=os.OpenFile("decisions.trace",os.O_CREATE|os.O_WRONLY|os.O_APPEND,0600)
    if err!=nil { panic(err) }
    flag:=0
    if accepted { flag=1 }
    var elapsed time.Duration
    if p.extra>0 { elapsed=now-p.start }
    if _,err=fmt.Fprintln(f,stamp,int64(base),int64(delay),delivered,before,d.rate,d.pulse.extra,
        int64(p.duration),p.extra,p.sent,int64(p.stopped-p.start),int64(elapsed),flag);err!=nil { panic(err) }
    if err=f.Close();err!=nil {panic(err)}
}
