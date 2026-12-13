package socks

import (
	"context"
	xnet "github.com/xtls/xray-core/common/net"
	"net"
	"testing"
	"testing/synctest"
	"time"
)

func TestGroupBudget(t *testing.T) {
	var b groupBudget
	for _, item := range [][2]int{{0, 1}, {5, 1}, {90, 1}, {1500, 1}, {1520, 1}, {3000, 0}, {3010, 0}, {4900, 0}, {5050, 4}, {5090, 4}, {6060, 1}, {7060, 0}, {7310, 4}} {
		if got := b.update(time.UnixMilli(int64(item[0]))); got != item[1] {
			t.Fatalf("offset %d: got %d, want %d", item[0], got, item[1])
		}
	}
}

func TestDiscardClosedSlotWithoutLosingOtherSpare(t *testing.T) {
	t.Chdir(t.TempDir())
	listener, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	var pool groupReserve
	// Disable replenishment so a nil dialer is sufficient.
	prior := groupMode
	defer func() { groupMode = prior }()
	groupMode = "adaptive"
	pool.budget = groupBudget{start: time.Now().Add(-2 * time.Second), quiet: 1}
	for i := range 2 {
		c, err := net.Dial("tcp4", listener.Addr().String())
		if err != nil {
			t.Fatal(err)
		}
		defer c.Close()
		p, err := listener.Accept()
		if err != nil {
			t.Fatal(err)
		}
		defer p.Close()
		s := &pool.slots[i]
		s.spare = c
		s.expires = time.Now().Add(time.Second)
		s.timer = time.AfterFunc(time.Second, func() {})
		defer s.timer.Stop()
		if i == 0 {
			c.Close()
		}
	}
	want := pool.slots[1].spare
	if got := pool.take(nil, xnet.Destination{}, "warm"); got != want {
		t.Fatal("healthy spare not used")
	}
	if pool.take(nil, xnet.Destination{}, "warm") != nil {
		t.Fatal("duplicate handoff")
	}
}

func TestObservedGroup(t *testing.T) {
	var b groupBudget
	for _, x := range []struct {
		ms    int64
		hit   bool
		limit int
	}{
		{0, false, 4}, {5, false, 4}, {1002, true, 4},
		{1004, false, 4}, {2005, true, 4}, {3610, false, 1},
		{3612, false, 1}, {5120, false, 0}, {5125, false, 0},
		{5610, false, 4}, {6620, false, 1}, {6621, true, 4},
	} {
		if got := b.observe(time.UnixMilli(x.ms), x.hit); got != x.limit {
			t.Fatalf("offset %d: got %d, want %d", x.ms, got, x.limit)
		}
	}
}

func TestRecoveryBudget(t *testing.T) {
	var b recoveryBudget
	for _, x := range []struct {
		ms          int64
		hit, closed bool
		limit       int
	}{
		{0, false, false, 4}, {10, false, false, 4},
		{1600, false, false, 0}, {1620, false, false, 0},
		{3200, false, false, 0}, {4201, false, false, 1},
		{5202, true, false, 4}, {6204, false, true, 4},
		{6210, false, false, 4}, {7206, true, false, 4},
		{8207, false, true, 4}, {9209, false, true, 0},
		{9450, false, false, 0}, {11208, false, false, 0},
		{11209, false, false, 0}, {11310, false, false, 1}, {11311, false, false, 1}, {12210, true, true, 4},
		{13310, false, false, 0}, {13810, false, false, 4},
	} {
		if got := b.admit(time.UnixMilli(x.ms), x.hit, x.closed); got != x.limit {
			t.Fatalf("offset %d: got %d, want %d", x.ms, got, x.limit)
		}
	}
}

func TestRecoveryProbeMustSucceedBeforeFullRefill(t *testing.T) {
	var b recoveryBudget
	for _, step := range []struct {
		ms     int64
		closed bool
		want   int
	}{
		{0, false, 4}, {1020, true, 4}, {2040, true, 0},
		{3060, false, 0}, {4080, false, 1}, {4081, false, 1},
		{5100, true, 0}, {6120, false, 0}, {7140, false, 1},
		{7150, false, 1},
	} {
		if got := b.admit(time.UnixMilli(step.ms), false, step.closed); got != step.want {
			t.Fatalf("at %d ms: got %d want %d", step.ms, got, step.want)
		}
	}
	if b.admit(time.UnixMilli(8160), true, false) != 4 {
		t.Fatal("healthy probe did not restore capacity")
	}
}

func TestSecondArrival(t *testing.T) {
	var s secondArrival
	var b recoveryBudget
	for _, pair := range [][2]int{{0, 4}, {2000, 0}, {4000, 0}, {4062, 1}, {4063, 0}, {4187, 4}, {6500, 0}, {6600, 4}} {
		if got := s.admit(&b, time.UnixMilli(int64(pair[0])), false, false); got != pair[1] {
			t.Fatalf("%v gave %d", pair, got)
		}
	}
	if s.admit(&b, time.UnixMilli(9000), false, false) != 0 {
		t.Fatal("quiet arrival")
	}
	b.resume = time.UnixMilli(11000)
	for _, ms := range []int64{9062, 10990, 11001, 11050} {
		if s.admit(&b, time.UnixMilli(ms), false, false) != 0 {
			t.Fatal("probe during cooldown", ms)
		}
	}
}

func TestOnePendingWaiter(t *testing.T) {
	now := time.Now()
	p := &pendingFill{started: now.Add(-60 * time.Millisecond), done: make(chan struct{})}
	g := groupReserve{pending: p, lastSetup: 80 * time.Millisecond}
	if done, _ := g.pendingWait(p.started); done != nil {
		t.Fatal("early wait")
	}
	if done, _ := g.pendingWait(p.started.Add(g.lastSetup)); done != nil {
		t.Fatal("late wait")
	}
	g.recovery.retry = true
	if done, _ := g.pendingWait(now); done != nil {
		t.Fatal("wait during retry")
	}
	g.recovery.retry = false
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	g.waitPending(ctx)
	done, budget := g.pendingWait(now)
	if done != p.done || budget != g.lastSetup/3 {
		t.Fatal("no matching fill")
	}
	if done, _ := g.pendingWait(now); done != nil {
		t.Fatal("second waiter")
	}
	p.claimed = false
	g.lastSetup = time.Second
	if _, budget := g.pendingWait(p.started.Add(990 * time.Millisecond)); budget != 30*time.Millisecond {
		t.Fatal("unbounded delay", budget)
	}
}

func TestPendingWakeupAndFallback(t *testing.T) {
	for _, mode := range []string{"timeout", "ready", "cancel"} {
		synctest.Test(t, func(t *testing.T) {
			start := time.Now()
			p := &pendingFill{started: start.Add(-980 * time.Millisecond), done: make(chan struct{})}
			g := groupReserve{pending: p, lastSetup: time.Second}
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			finished := make(chan struct{})
			go func() {
				g.waitPending(ctx)
				close(finished)
			}()
			synctest.Wait()
			if !p.claimed || !g.mu.TryLock() {
				t.Fatal("expected waiting outside lock")
			}
			g.mu.Unlock()
			want := 30 * time.Millisecond
			switch mode {
			case "ready":
				close(p.done)
				want = 0
			case "cancel":
				cancel()
				want = 0
			}
			<-finished
			if time.Since(start) != want {
				t.Fatalf("%s waited %s", mode, time.Since(start))
			}
		})
	}
}

func TestBurstPrediction(t *testing.T) {
	var h burstHistory
	var b recoveryBudget
	call := func(ms int64, closed bool) int {
		return h.admit(&b, time.UnixMilli(ms), 80*time.Millisecond, false, closed)
	}
	for _, step := range []struct {
		ms int64
		want int
	}{{0, 4}, {2000, 0}, {2062, 0}, {3200, 0}, {5200, 1}, {7200, 0}, {7262, 0}, {9262, 1}} {
		if got := call(step.ms, false); got != step.want {
			t.Fatal(step.ms, got, step.want)
		}
	}
	call(9324, false)
	call(11324, true)
	if h.learnedGap != 0 || h.pendingGap != 0 {
		t.Fatal("failure retained demand prediction")
	}
}

func TestSparseAndSimultaneousArrivals(t *testing.T) {
	var h burstHistory
	var b recoveryBudget
	for i := range 25 {
		now := time.Unix(int64(i*2), 0)
		for range 4 {
			if got := h.admit(&b, now, 80*time.Millisecond, false, false); i > 0 && got != 0 {
				t.Fatal("speculative admission for sparse simultaneous group")
			}
		}
	}
}

func TestSpareBudget(t *testing.T) {
	var b spareBudget
	start := time.Unix(1, 0)
	for i := 0; i < 50; i++ {
		hit := i != 1 && i != 4
		got := b.allow(start.Add(time.Duration(i)*125*time.Millisecond), i == 1, hit)
		if got != (hit && i > 1 && i < 17) {
			t.Fatalf("unexpected admission at %d", i)
		}
	}
	for i := 50; i < 100; i++ {
		if b.allow(start.Add(time.Duration(i)*125*time.Millisecond), true, false) {
			t.Fatal("retry on failure")
		}
	}
	if b.allow(start.Add(13*time.Second), false, true) {
		t.Fatal("idle demand retained")
	}
}

func TestFollowEarlyArrival(t *testing.T) {
	prior := groupMode
	defer func() { groupMode = prior }()
	for _, tc := range []struct {
		mode string
		more []int64
		want int
	}{
		{"cadence", []int64{2030, 2187}, 0},
		{"follow", []int64{2030, 2187}, 1},
		{"follow", []int64{2030, 2060}, 1},
		{"follow", []int64{2030}, 0},
		{"follow", []int64{2030, 2050, 2187}, 0},
		{"follow", []int64{2030, 3000}, 0},
	} {
		groupMode = tc.mode
		var h burstHistory
		var b recoveryBudget
		step := func(ms int64) int {
			return h.admit(&b, time.UnixMilli(ms), 80*time.Millisecond, false, false)
		}
		step(0)
		step(2000)
		for _, ms := range tc.more {
			step(ms)
		}
		if n := step(tc.more[len(tc.more)-1] + 2000); n != tc.want {
			t.Fatal(tc.mode, tc.more, n)
		}
		if step(tc.more[len(tc.more)-1]+4000) != 0 {
			t.Fatal("reused prediction")
		}
	}
}
