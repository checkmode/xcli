
func TestRatePulse(t *testing.T) {
    t.Chdir(t.TempDir())
    t.Setenv("XCLI_HY2_PACING","rttprobe")
    d:=NewInboundSender(8000000,false).bounded
    if d==nil || !d.probing { t.Fatal("inactive") }
    for _,ms:=range []int{5,20,40,120,250} {
        d.rate=4000000
        base:=time.Duration(ms)*time.Millisecond
        d.beginPulse(time.Second,base,8000000)
        if d.target(8000000)<=d.rate || d.target(8000000)>4500000 || int64(d.pulse.extra)*int64(base)>16384*1e9 { t.Fatal(ms,d) }
        d.pulse.account(time.Second+base,1200)
        if d.target(8000000)!=d.rate { t.Fatal("pulse still active") }
        if !d.measurePulse(time.Second+2*base,base,0,4300000,8000000) { t.Fatal("missed delivery") }
        for _,test:=range []struct{rate congestion.ByteCount; delay time.Duration}{{4000000,0},{4300000,20*time.Millisecond}} {
            d.beginPulse(time.Second,base,8000000)
            d.pulse.account(time.Second+base,1400)
            if d.measurePulse(time.Second+2*base,base,test.delay,test.rate,8000000) { t.Fatal("false recovery") }
        }
    }
}
