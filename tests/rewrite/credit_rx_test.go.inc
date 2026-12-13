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
