package brutal

import (
	"github.com/apernet/quic-go/congestion"
	"github.com/apernet/quic-go/monotime"
	"testing"
	"time"
)

func TestPacing(t *testing.T) {
	const cap = 7500000
	const base = 40 * time.Millisecond
	t.Setenv("XCLI_PACING_FIXTURE", "stock")
	if NewBrutalSender(cap, false).trial != nil {
		t.Fatal("stock changed")
	}
	t.Setenv("XCLI_PACING_FIXTURE", "adaptive")
	d := NewBrutalSender(cap, false).trial
	now := time.Second
	step := func(smooth time.Duration, n congestion.ByteCount) {
		d.observe(now, base, smooth, cap, []congestion.AckedPacketInfo{{BytesAcked: n}})
		now += 80 * time.Millisecond
		if d.rate > cap || d.rate < cap/10 {
			t.Fatal(d.rate)
		}
	}
	step(base, 1024)
	step(75*time.Millisecond, 340000)
	if d.rate != cap*55/100 {
		t.Fatal(d.rate)
	}
	before := d.rate
	step(45*time.Millisecond, 340000)
	step(100*time.Millisecond, 64)
	now += time.Second
	step(90*time.Millisecond, 200000)
	if d.rate != before {
		t.Fatal("hysteresis or idle", d.rate)
	}
	for range 15 {
		step(base, 600000)
	}
	if d.rate != cap {
		t.Fatal("no recovery", d.rate)
	}
	for range 30 {
		step(120*time.Millisecond, 20000)
	}
	if d.rate != cap/10 {
		t.Fatal("floor", d.rate)
	}
}

type pacingRTT struct {
	congestion.RTTStatsProvider
}

func (pacingRTT) MinRTT() time.Duration      { return 40 * time.Millisecond }
func (pacingRTT) SmoothedRTT() time.Duration { return 70 * time.Millisecond }

func TestPacingIntegration(t *testing.T) {
	for _, mode := range []string{"stock", "adaptive"} {
		t.Setenv("XCLI_PACING_FIXTURE", mode)
		s := NewBrutalSender(7500000, true)
		s.SetRTTStatsProvider(pacingRTT{})
		for _, ms := range []int{1000, 1080} {
			s.OnCongestionEventEx(0, monotime.Time(time.Duration(ms)*time.Millisecond),
				[]congestion.AckedPacketInfo{{BytesAcked: 160000}}, nil)
		}
		want := congestion.ByteCount(1050000)
		if mode == "adaptive" {
			want = 206250
		}
		if got := s.GetCongestionWindow(); got != want {
			t.Fatalf("%s cwnd %d want %d", mode, got, want)
		}
		if !s.CanSend(want-1) || s.CanSend(want+1) {
			t.Fatal("flight bound not used")
		}
	}
}
