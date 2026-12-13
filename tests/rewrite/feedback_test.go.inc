
func TestRecoveryEvidence(t *testing.T) {
    t.Chdir(t.TempDir())
    for _,mode:=range []string{"fbbase","fbfast","fback"} {
        t.Setenv("XCLI_HY2_PACING", mode)
        d:=NewInboundSender(8000000,false).bounded
        if d==nil || d.capped || d.fast!=(mode=="fbfast") || d.feedback!=(mode=="fback") { t.Fatal(mode) }
        d.blocked,d.rate=3000000,3400000
        if d.allowJump(3200000) || !d.allowJump(3300000) { t.Fatal("bottleneck threshold") }
        d.rate=4000000
        if d.allowJump(3799999) || !d.allowJump(3800000) { t.Fatal("delivery threshold") }
        d.observe(time.Second,40*time.Millisecond,40*time.Millisecond,8000000,[]congestion.AckedPacketInfo{{BytesAcked:1000}})
        if d.blocked!=0 || d.allowJump(5000000) || d.feedback!=(mode=="fback") { t.Fatal("reset") }
    }
}
