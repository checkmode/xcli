package brutal

import (
	"github.com/apernet/quic-go/congestion"
	"testing"
	"time"
)

func TestInboundOptIn(t *testing.T) {
	for _, mode := range []string{"", "stock", "typo", "bounded"} {
		t.Setenv("XCLI_HY2_PACING", mode)
		if (NewInboundSender(7500000, false).bounded != nil) != (mode == "bounded") {
			t.Fatal(mode)
		}
		if NewBrutalSender(7500000, false).bounded != nil || NewInboundSender(7500000, true).bounded != nil ||
			NewInboundSender(0, false).bounded != nil {
			t.Fatal("unexpected opt-in")
		}
	}
}

func TestBoundedResponse(t *testing.T) {
	d := boundedControl{rate: 1000000}
	t0 := time.Second
	ack := func(delta int, smooth int, n congestion.ByteCount) {
		d.observe(t0+time.Duration(delta)*time.Millisecond, 40*time.Millisecond, time.Duration(smooth)*time.Millisecond, 1000000, []congestion.AckedPacketInfo{{BytesAcked: n}})
	}
	ack(0, 40, 1200)
	ack(80, 60, 40000)
	if d.rate != 550000 {
		t.Fatal(d)
	}
	ack(160, 40, 80000)
	if d.rate != 584375 {
		t.Fatal(d)
	}
	d.bank = 100 * time.Millisecond
	for i := 3; i <= 5; i++ {
		ack(i*80, 40, 80000)
	}
	if d.target(1000000) != 1250000 || d.rate != 1000000 {
		t.Fatal(d)
	}
	d.sentAt = t0
	d.charge(t0+time.Millisecond, 2000, 1000000)
	if d.bank != 99*time.Millisecond {
		t.Fatal(d)
	}
	d.charge(t0+time.Second, 1000, 1000000)
	if d.bank != 0 || d.boost {
		t.Fatal(d)
	}
	ack(1000, 40, 500)
	ack(1080, 80, 1000)
	if d.rate != 1000000 || d.boost {
		t.Fatal("sparse ACKs")
	}
}
