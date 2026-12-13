package quic

import "testing"

func TestCreditTrigger(t *testing.T) {
    prior := rxMode
    defer func() { rxMode = prior }()
    for _, rxMode = range []string{"adaptive", "fixed"} {
        c := &streamFlowController{}
        c.receiveWindow = 704<<10
        c.receiveWindowSize = c.receiveWindow
        c.maxReceiveWindowSize = 2048<<10
        c.observeCredit(672<<10)
        c.highestReceived = 672<<10
        c.observeCredit((544<<10)+1)
        if c.rx.trigger != 0 || c.rx.low != 1 || c.rx.minimum != 32<<10 { t.Fatal(c.rx) }
        c.observeCredit(544<<10)
        c.grantCredit()
        if c.rx.trigger != 672<<10 || c.rx.promoted != 0 { t.Fatal(c.rx) }
        c.bytesRead = 256<<10
        c.grantCredit()
        if (c.rx.promoted != 0) != (rxMode == "adaptive") { t.Fatal(c.rx) }
        if c.receiveWindow != 704<<10 || c.receiveWindowSize > c.maxReceiveWindowSize { t.Fatal(c.rx) }
    }
}

func TestEarlyCreditWatermark(t *testing.T) {
    prior := rxMode
    defer func(){ rxMode = prior }()
    rxMode = "early"
    c := receiveFlowController{receiveWindowSize: 704<<10, maxReceiveWindowSize: 2048<<10}
    c.receiveWindow = c.receiveWindowSize
    c.bytesRead = (44<<10)-1
    if c.hasWindowUpdate() { t.Fatal("premature grant") }
    c.bytesRead++
    if !c.hasWindowUpdate() { t.Fatal("missing early grant") }
    c.receiveWindow += (8<<20)-1
    c.bytesRead += (8<<20)-1
    if !c.hasWindowUpdate() { t.Fatal("lost queued grant at 8 MiB") }
    c.receiveWindow = c.bytesRead+c.receiveWindowSize
    c.bytesRead += 44<<10
    if c.hasWindowUpdate() { t.Fatal("late grant still using startup threshold") }
    c.bytesRead += 132<<10
    if !c.hasWindowUpdate() { t.Fatal("normal grant missing") }
    c.receiveWindow = c.receiveWindowSize
    c.bytesRead = 44<<10
    rxMode = "adaptive"
    if c.hasWindowUpdate() { t.Fatal("changed reference") }
    rxMode = "early"
    c.maxReceiveWindowSize = c.receiveWindowSize
    if c.hasWindowUpdate() { t.Fatal("changed fixed grant") }
}
