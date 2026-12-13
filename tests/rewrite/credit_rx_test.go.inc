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

func TestGlideHonorsInitialGrant(t *testing.T) {
    prior := rxMode
    defer func(){ rxMode = prior }()
    rxMode = "glide"
    c := newStreamFlowController(1, nil, 8<<20, 8<<20, 0, nil, nil)
    c.observeCredit(1<<20)
    if c.rx.initial != 8<<20 || c.receiveWindowSize != 704<<10 { t.Fatal(c.rx) }
    c.bytesRead = (8<<20)-(528<<10)-1
    if c.hasWindowUpdate() || c.getWindowUpdate(0) != 0 { t.Fatal("early refill") }
    c.bytesRead++
    old := c.receiveWindow
    if c.getWindowUpdate(0) != old+(176<<10) { t.Fatal("invalid next offset") }
    c.rx.trigger = 1<<20
    c.highestReceived = 8<<20
    c.grantCredit()
    if c.rx.promoted != 0 { t.Fatal("growth before next eligible grant") }
    c.bytesRead += 176<<10
    c.grantCredit()
    if c.receiveWindowSize != 8<<20 || c.rx.promoted == 0 { t.Fatal("missed growth") }
    if refillSize(2048<<10, 8<<20) != 2048<<10 { t.Fatal("changed unrelated stream") }
    rxMode = "base"
    if refillSize(8<<20, 8<<20) != 8<<20 { t.Fatal("changed control") }
}

func TestRestoreOnDeepFrame(t *testing.T) {
    prior := rxMode
    defer func(){ rxMode = prior }()
    rxMode = "restore"
    c := newStreamFlowController(1, nil, 8<<20, 8<<20, 0, nil, nil)
    c.highestReceived = 3<<20
    c.bytesRead = 2<<20
    if err := c.UpdateHighestReceived((3<<20)-(128<<10)+1, false, 0); err != nil { t.Fatal(err) }
    if c.hasWindowUpdate() || c.rx.promoted != 0 { t.Fatal("shallow reordering") }
    if err := c.UpdateHighestReceived((3<<20)-(128<<10), false, 0); err != nil { t.Fatal(err) }
    if !c.hasWindowUpdate() || c.receiveWindow != 8<<20 || c.rx.promoted != 3<<20 { t.Fatal("restore") }
    c.highestReceived = 4<<20
    c.observeCredit(1<<20)
    if c.rx.promoted != 3<<20 || c.rx.deep != 2 { t.Fatal("repeated growth") }
    if refillSize(704<<10, 8<<20) != 704<<10 { t.Fatal("unrelated stream") }
}

func TestStepLimitsRefill(t *testing.T) {
    prior := rxMode
    defer func(){ rxMode = prior }()
    rxMode = "step"
    c := newStreamFlowController(1, nil, 8<<20, 8<<20, 0, nil, nil)
    c.highestReceived = 8<<20
    c.observeCredit((8<<20)-(128<<10))
    c.bytesRead = (8<<20)-(528<<10)-1
    c.grantCredit()
    if c.rx.promoted != 0 || c.receiveWindowSize != 704<<10 { t.Fatal("premature update") }
    c.bytesRead++
    c.grantCredit()
    if c.rx.promoted != 8<<20 || c.receiveWindowSize != 896<<10 || !c.holdRefill() { t.Fatal("wrong step") }
    if c.getWindowUpdate(0) != (8<<20)+(368<<10) { t.Fatal("wrong offset") }
    c.bytesRead += (224<<10)-1
    if c.hasWindowUpdate() { t.Fatal("early update") }
    c.bytesRead++
    c.highestReceived += 224<<10
    c.grantCredit()
    if c.getWindowUpdate(0) != c.bytesRead+(896<<10) || c.rx.promoted != 8<<20 { t.Fatal("repeated growth") }
}
