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
	for _, mode := range []string{"stock", "adaptive", "rapid", "flight"} {
		t.Setenv("XCLI_PACING_FIXTURE", mode)
		s := NewBrutalSender(7500000, true)
		s.SetRTTStatsProvider(pacingRTT{})
		for _, ms := range []int{1000, 1080} {
			s.OnCongestionEventEx(0, monotime.Time(time.Duration(ms)*time.Millisecond),
				[]congestion.AckedPacketInfo{{BytesAcked: 160000}}, nil)
		}
		want := congestion.ByteCount(1050000)
		if mode != "stock" {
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

func TestRapidRequiresTwoLoadedSamples(t *testing.T) {
	const base = 40 * time.Millisecond
	for _, name := range []string{"flight", "adaptive", "rapid"} {
		t.Setenv("XCLI_PACING_FIXTURE", name)
		s := NewBrutalSender(7500000, true)
		d := s.trial
		if d.flightOnly != (name == "flight") {
			t.Fatal("pacer mode", name)
		}
		d.rate = 4000000
		now := time.Second
		feed := func(n congestion.ByteCount, delay time.Duration) {
			d.observe(now, base, base+delay, 7500000, []congestion.AckedPacketInfo{{BytesAcked: n}})
			now += 80 * time.Millisecond
		}
		feed(1000, 0)
		feed(330000, 0)
		if d.rate != 4250000 {
			t.Fatal("first probe", d.rate)
		}
		feed(350000, 0)
		if name != "rapid" {
			if d.rate != 4515625 {
				t.Fatal("ordinary probe", d.rate)
			}
			continue
		}
		if d.rate != 5312500 {
			t.Fatal("fast probe", d.rate)
		}
		feed(8000, 0)
		feed(450000, 0)
		if d.rate != 5644531 {
			t.Fatal("sparse samples must reset", d.rate)
		}
		feed(500000, 0)
		feed(600000, 0)
		if d.rate != 7500000 {
			t.Fatal("ceiling", d.rate)
		}
		feed(280000, 25*time.Millisecond)
		if d.rate != 4125000 || d.clean {
			t.Fatal("second reduction", d.rate)
		}
	}
}

func TestRecoveryAllowance(t *testing.T) {
	const ceiling = 7500000
	const base = 40 * time.Millisecond
	const window = 2 * base
	t.Setenv("XCLI_PACING_FIXTURE", "credit")
	for _, off := range []bool{false, true} {
		s := NewBrutalSender(ceiling, off)
		s.SetRTTStatsProvider(pacingRTT{})
		d := s.trial
		if d == nil || d.compensate == off {
			t.Fatal("compensation selection")
		}
		now := time.Second
		feed := func(n congestion.ByteCount, delay time.Duration) {
			d.observe(now, base, base+delay, ceiling, []congestion.AckedPacketInfo{{BytesAcked: n}})
			if d.rate > ceiling*5/4 || d.rate < ceiling/10 {
				t.Fatal("bounds", d.rate)
			}
			now += window
		}
		for range 8 {
			feed(600000, 0)
		}
		if d.rate != ceiling || d.allowance != 0 {
			t.Fatal("unearned credit")
		}
		feed(300000, 20*time.Millisecond)
		for range 40 {
			feed(330000, 5*time.Millisecond)
		}
		if !off && d.allowance != 4*time.Second {
			t.Fatal("credit cap", d.allowance)
		}
		for range 5 {
			feed(600000, 0)
		}
		if off {
			if d.rate != ceiling || d.allowance != 0 || d.until != 0 {
				t.Fatal("disabled compensation must respect ceiling")
			}
			continue
		}
		if d.rate != ceiling*5/4 || d.until == 0 || d.allowance != 0 {
			t.Fatal("missing recovery", *d)
		}
		active := *d
		feed(750000, 5*time.Millisecond)
		if d.rate != ceiling || d.until != 0 {
			t.Fatal("queue did not cancel boost")
		}
		*d = active
		feed(1000, 0)
		if d.rate != ceiling || d.until != 0 {
			t.Fatal("sparse sample did not cancel boost")
		}
		*d = active
		s.OnPacketSent(monotime.Time(d.idleAt), 0, 0, 100, true)
		if d.rate != ceiling || d.until != 0 {
			t.Fatal("idle expiry")
		}
		*d = active
		until := d.until
		for now < until {
			feed(750000, 0)
		}
		s.OnPacketSent(monotime.Time(until), 0, 0, 100, true)
		if d.rate != ceiling || d.until != 0 {
			t.Fatal("deadline expiry")
		}
	}
}

func TestCarryThinInterval(t *testing.T) {
	const ceiling = 7500000
	const base = 40 * time.Millisecond
	for _, mode := range []string{"carry", "credit"} {
		t.Setenv("XCLI_PACING_FIXTURE", mode)
		d := NewBrutalSender(ceiling, false).trial
		now := time.Second
		feed := func(n congestion.ByteCount) {
			d.observe(now, base, base+5*time.Millisecond, ceiling, []congestion.AckedPacketInfo{{BytesAcked: n}})
			now += 2 * base
		}
		feed(1000)
		d.rate = ceiling / 2
		feed(300000)
		saved := d.allowance
		if saved != 160*time.Millisecond {
			t.Fatal("unexpected earnings", saved)
		}
		feed(120000)
		if mode == "credit" {
			if d.allowance != 0 {
				t.Fatal("original credit changed")
			}
			continue
		}
		if !d.stalled || d.allowance != saved {
			t.Fatal("first stall should hold", *d)
		}
		feed(120000)
		if d.stalled || d.allowance != 0 {
			t.Fatal("second stall must discard", *d)
		}
		feed(300000)
		feed(120000)
		feed(300000)
		if d.stalled || d.allowance != 2*saved {
			t.Fatal("busy interval after stall", *d)
		}
		feed(8000)
		if d.allowance != 0 {
			t.Fatal("application idle")
		}
		d.rate = ceiling * 5 / 4
		d.until = now + time.Second
		feed(100000)
		if d.until != 0 || d.rate != ceiling {
			t.Fatal("active boost must end")
		}
	}
}

func TestPairBudget(t *testing.T) {
	var p pairBudget
	a, b, c := new(deliveryControl), new(deliveryControl), new(deliveryControl)
	if p.mix(a, 100, 10, 60, 40) != 40 || p.mix(b, 101, 10, 60, 60) != 50 ||
		p.mix(c, 102, 10, 60, 30) != 30 || p.mix(a, 103, 10, 60, 20) != 40 ||
		p.mix(b, 104, 10, 80, 80) != 80 || p.mix(a, 105, 10, 60, 25) != 25 ||
		p.mix(b, 106, 10, 60, 55) != 40 || p.mix(a, 127, 10, 60, 60) != 60 ||
		p.mix(c, 128, 10, 60, 30) != 45 {
		t.Fatal("unexpected sharing, stale sample or invalid pair")
	}
	t.Setenv("XCLI_PACING_FIXTURE", "balance")
	done := make(chan bool, 2)
	for range 2 {
		s := NewBrutalSender(7500000, true)
		if !s.trial.balance || !s.trial.rapid || s.trial.compensate {
			t.Fatal("wrong mode")
		}
		go func() {
			for i := range 1000 {
				p.mix(s.trial, time.Duration(i+200), 10, 60, 30)
			}
			done <- true
		}()
	}
	<-done
	<-done
}

func TestPairUsesLoadedSamples(t *testing.T) {
	t.Setenv("XCLI_PACING_FIXTURE", "balance")
	const cap = 7500000
	const base = 40 * time.Millisecond
	a := NewBrutalSender(cap, true).trial
	b := NewBrutalSender(cap, true).trial
	step := func(d *deliveryControl, ms int, delay time.Duration, size congestion.ByteCount) {
		d.observe(time.Duration(ms)*time.Millisecond, base, base+delay, cap,
			[]congestion.AckedPacketInfo{{BytesAcked: size}})
	}
	step(a, 1000, 0, 100)
	step(b, 1001, 0, 100)
	step(a, 1080, base, 160000)
	step(b, 1081, 0, 600000)
	if a.rate != cap*55/100 || b.rate != (cap+cap*55/100)/2 {
		t.Fatalf("missing exchange %d %d", a.rate, b.rate)
	}
	step(a, 1160, 0, 100)
	step(a, 1240, 0, 100)
	step(b, 1241, 0, 1200000)
	if b.rate != (cap+cap*55/100)/2*5/4 {
		t.Fatal("thin traffic renewed a stale offer", b.rate)
	}
}

func TestBoundedCatchup(t *testing.T) {
	t.Setenv("XCLI_PACING_FIXTURE", "catchup")
	var p pairBudget
	a := NewBrutalSender(1000, true).trial
	b := NewBrutalSender(1000, true).trial
	a.progress = 10000
	p.mix(a, 1, 10, 1000, 800)
	if p.mix(b, 2, 10, 1000, 800) != 900 || p.mix(a, 3, 10, 1000, 800) != 700 {
		t.Fatal("missing bounded catchup")
	}
	p.mix(b, 4, 10, 1000, 990)
	p.mix(a, 5, 10, 1000, 990)
	if p.mix(b, 6, 10, 1000, 990) != 1000 || p.mix(a, 7, 10, 1000, 990) != 980 {
		t.Fatal("ceiling")
	}
	if p.mix(a, 30, 10, 1000, 800) != 800 {
		t.Fatal("stale debt")
	}
}

func TestCatchupUsesCurrentBulkPeriod(t *testing.T) {
	t.Setenv("XCLI_PACING_FIXTURE", "catchup")
	const base = 40 * time.Millisecond
	s := NewBrutalSender(7500000, true).trial
	tick := func(ms, bytes int) {
		s.observe(time.Duration(ms)*time.Millisecond, base, base, 7500000,
			[]congestion.AckedPacketInfo{{BytesAcked: congestion.ByteCount(bytes)}})
	}
	tick(10000, 100)
	tick(10080, 600000)
	tick(10160, 600000)
	if s.progress != 1200100 {
		t.Fatal("missing bulk progress", s.progress)
	}
	for ms := 10240; ms <= 10400; ms += 80 {
		tick(ms, 500)
	}
	tick(10480, 500000)
	if s.progress != 500000 {
		t.Fatal("echoes retained old progress", s.progress)
	}
}

func TestPulseRecoveryGate(t *testing.T) {
	const cap = 7500000
	const base = 40 * time.Millisecond
	for _, tc := range []struct {
		mode  string
		delay time.Duration
		count congestion.ByteCount
		clean bool
		want  congestion.ByteCount
	}{
		{"rapid", 0, 200000, true, 5000000},
		{"pulse", 0, 200000, true, 6250000},
		{"pulse", 2 * time.Millisecond, 200000, true, 5000000},
		{"pulse", 0, 160000, true, 5000000},
		{"pulse", 0, 200000, false, 5000000},
	} {
		t.Setenv("XCLI_PACING_FIXTURE", tc.mode)
		d := NewBrutalSender(cap, false).trial
		d.start, d.last, d.rate, d.clean = time.Second, time.Second, 5000000, tc.clean
		d.observe(time.Second+base, base, base+tc.delay, cap, []congestion.AckedPacketInfo{{BytesAcked: tc.count}})
		if d.rate != tc.want || d.compensate || d.balance {
			t.Fatal(tc, d.rate)
		}
	}
}

func TestPulseBackoffAndSilence(t *testing.T) {
	const cap = 7500000
	t.Setenv("XCLI_PACING_FIXTURE", "pulse")
	for _, base := range []time.Duration{20 * time.Millisecond, 40 * time.Millisecond, 120 * time.Millisecond} {
		d := NewBrutalSender(cap, true).trial
		now := time.Second
		step := max(40*time.Millisecond, base)
		feed := func(delta, delay time.Duration, n congestion.ByteCount) {
			now += delta
			d.observe(now, base, base+delay, cap, []congestion.AckedPacketInfo{{BytesAcked: n}})
			if d.rate > cap || d.rate < cap/10 {
				t.Fatal("bounds", d.rate)
			}
		}
		feed(0, 0, 100)
		feed(2*step, base, 20000)
		if d.rate != cap*55/100 {
			t.Fatal("queue backoff", d.rate)
		}
		feed(2*step, 0, 1200000)
		if !d.clean {
			t.Fatal("missing full sample")
		}
		prev := d.rate
		feed(step-1, 0, 1200000)
		if d.rate != prev {
			t.Fatal("early probe")
		}
		feed(1, 0, 10)
		if d.rate != prev+prev/4 {
			t.Fatal("half window", d.rate)
		}
		prev = d.rate
		feed(step, base, 1200000)
		if d.rate != prev {
			t.Fatal("short queued sample was accepted")
		}
		feed(step, base, 1200000)
		if d.rate >= prev || d.clean {
			t.Fatal("queue reaction")
		}
		feed(2*step, 0, 1200000)
		prev = d.rate
		feed(7*step, 0, 100)
		feed(step, 0, 1200000)
		if d.rate != prev || d.clean {
			t.Fatal("reused clean signal across idle period")
		}
	}
}

func TestLedgerChargesAndIdle(t *testing.T) {
	const cap = 7500000
	t.Setenv("XCLI_PACING_FIXTURE", "ledger")
	if NewBrutalSender(cap, true).trial.ledger {
		t.Fatal("disabled compensation must use Rapid")
	}
	d := NewBrutalSender(cap, false).trial
	d.rate = cap / 2
	now := time.Second
	d.charge(now, 1500, cap)
	for range 1000 {
		now += 400 * time.Microsecond
		d.charge(now, 1500, cap)
	}
	if d.bank != 200*time.Millisecond {
		t.Fatal(d.bank)
	}
	d.rate, d.boost = cap, true
	if d.target(cap) != cap*5/4 {
		t.Fatal("no boost")
	}
	for range 5000 {
		now += 160 * time.Microsecond
		d.charge(now, 1500, cap)
	}
	if d.boost || d.bank != 0 || d.target(cap) != cap {
		t.Fatal("overdraw")
	}
	d.bank, d.boost = time.Second, true
	d.charge(now+time.Second, 1500, cap)
	if d.boost || d.bank != 0 {
		t.Fatal("idle")
	}
}

func TestLedgerFeedback(t *testing.T) {
	const cap = 7500000
	const base = 40 * time.Millisecond
	d := deliveryControl{rate: cap, rapid: true, ledger: true}
	now := time.Second
	ack := func(delay time.Duration) {
		d.observe(now, base, base+delay, cap, []congestion.AckedPacketInfo{{BytesAcked: 600000}})
		now += 2 * base
	}
	ack(0)
	d.bank = time.Second
	ack(0)
	if d.boost {
		t.Fatal("single clean interval")
	}
	ack(0)
	if !d.boost {
		t.Fatal("missed recovery")
	}
	ack(12 * time.Millisecond)
	if d.boost || d.rate >= cap {
		t.Fatal("queue failed to stop premium")
	}
	d.sentAt = now
	d.charge(now+time.Millisecond, 1, cap)
	if d.bank != time.Second {
		t.Fatal("bank overflow")
	}
	d.charge(now+12*time.Millisecond, 1500, cap)
	if d.bank != time.Second-200*time.Microsecond {
		t.Fatal("earned across a send gap")
	}
	d.charge(now, 1, cap)
	if d.bank != 0 {
		t.Fatal("clock rollback")
	}
}

func TestBoundedFlightDuringRecovery(t *testing.T) {
	const cap = 7500000
	for _, mode := range []string{"ledger", "bounded"} {
		t.Setenv("XCLI_PACING_FIXTURE", mode)
		s := NewBrutalSender(cap, false)
		s.SetRTTStatsProvider(pacingRTT{})
		d := s.trial
		d.boost = true
		want := congestion.ByteCount(375000)
		if mode == "ledger" {
			want = 468750
		}
		if !d.ledger || d.target(cap) != cap*5/4 || s.GetCongestionWindow() != want || s.CanSend(want+1) {
			t.Fatal(mode, "incorrect recovery bound")
		}
		d.boost, d.rate = false, cap/2
		if s.GetCongestionWindow() != 187500 {
			t.Fatal(mode, "incorrect drain bound")
		}
	}
}

func TestEarlyQueueGrowth(t *testing.T) {
	const cap = 7500000
	base := 40*time.Millisecond
	for _, tc := range []struct {
		mode string
		delay, rise time.Duration
		bytes congestion.ByteCount
		reduce bool
	}{
		{"bounded", 12, 12, 120000, false},
		{"slope", 12, 12, 120000, true},
		{"slope", 12, 2, 120000, false},
		{"slope", 7, 7, 120000, false},
		{"slope", 12, 12, 1024, false},
	} {
		t.Setenv("XCLI_PACING_FIXTURE", tc.mode)
		d := NewBrutalSender(cap, false).trial
		if !d.bounded || !d.ledger { t.Fatal("lost bounded base") }
		now := time.Second
		d.observe(now, base, base+(tc.delay-tc.rise)*time.Millisecond, cap, []congestion.AckedPacketInfo{{BytesAcked: 1000}})
		d.observe(now+base, base, base+tc.delay*time.Millisecond, cap, []congestion.AckedPacketInfo{{BytesAcked: tc.bytes}})
		if (d.rate < cap) != tc.reduce { t.Fatalf("%+v got rate %v", tc, d.rate) }
	}
}

func TestFlightMargin(t *testing.T) {
    const cap = 7500000
    for _, tc := range []struct{mode, margin string; want congestion.ByteCount}{
        {"bounded", "base", 375000}, {"bounded", "trim", 315000}, {"rapid", "trim", 375000},
    } {
        t.Setenv("XCLI_PACING_FIXTURE", tc.mode)
        t.Setenv("XCLI_FLIGHT_LIMIT", tc.margin)
        s := NewBrutalSender(cap, false)
        s.SetRTTStatsProvider(pacingRTT{})
        d := s.trial
        if s.GetCongestionWindow() != tc.want || s.CanSend(tc.want+1) { t.Fatal(tc) }
        if d.flightWindow(cap, 4*time.Millisecond) != 37500 { t.Fatal("short path") }
        if tc.mode == "bounded" {
            d.boost = true
            if d.target(cap) != cap*5/4 || s.GetCongestionWindow() != tc.want { t.Fatal("boost") }
            d.boost, d.rate = false, cap/2
            if s.GetCongestionWindow() != tc.want/2 { t.Fatal("rate change") }
        }
    }
}

func TestFlightLease(t *testing.T) {
    const cap = 7500000
    t.Setenv("XCLI_PACING_FIXTURE", "bounded")
    t.Setenv("XCLI_FLIGHT_LIMIT", "lease")
    s := NewBrutalSender(cap, false)
    s.SetRTTStatsProvider(pacingRTT{})
    d := s.trial
    if !d.lease || !d.ledger || s.GetCongestionWindow() != 315000 { t.Fatal("initial window") }
    base := 40*time.Millisecond
    now := time.Second
    feed := func(gap, delay time.Duration) {
        now += gap
        d.observe(now, base, base+delay, cap, []congestion.AckedPacketInfo{{BytesAcked:600000}})
    }
    feed(0, 0)
    d.bank = 100*time.Millisecond
    feed(2*base, 0)
    if d.boost { t.Fatal("premature lease") }
    feed(2*base, 0)
    if !d.boost || s.GetCongestionWindow() != 375000 { t.Fatal("missing lease") }
    feed(time.Millisecond, 4*time.Millisecond)
    if d.boost || d.clean || s.GetCongestionWindow() != 315000 { t.Fatal("late revocation") }
    feed(2*base, 0)
    if d.boost { t.Fatal("unearned renewal") }
    feed(2*base, 0)
    if !d.boost { t.Fatal("missing renewal") }
    d.sentAt = now
    d.charge(now, cap/10, cap)
    if d.boost || d.bank != 0 || s.GetCongestionWindow() != 315000 { t.Fatal("exhausted lease") }
}

func TestIndependentWindowAndRevocation(t *testing.T) {
    const cap = 7864320
    for _, tc := range []struct {
        name string
        narrow, revoke bool
    }{
        {"base", false, false}, {"elastic", true, false},
        {"revoke", false, true}, {"lease", true, true},
    } {
        t.Run(tc.name, func(t *testing.T) {
            t.Setenv("XCLI_PACING_FIXTURE", "bounded")
            t.Setenv("XCLI_FLIGHT_LIMIT", tc.name)
            s := NewBrutalSender(cap, false)
            s.SetRTTStatsProvider(pacingRTT{})
            d := s.trial
            want := congestion.ByteCount(393216)
            if tc.narrow { want = 330301 }
            if s.GetCongestionWindow() != want { t.Fatal("initial cap") }
            d.last, d.start = time.Second, time.Second
            d.boost, d.clean, d.bank = true, true, time.Second/2
            if s.GetCongestionWindow() != 393216 { t.Fatal("premium cap") }
            d.observe(time.Second+time.Millisecond, 40*time.Millisecond, 44*time.Millisecond, cap,
                []congestion.AckedPacketInfo{{BytesAcked: 1400}})
            if d.boost == tc.revoke || d.clean == tc.revoke { t.Fatal("revocation") }
            if !tc.revoke { want = 393216 }
            if s.GetCongestionWindow() != want { t.Fatal("after feedback") }
        })
    }
}
