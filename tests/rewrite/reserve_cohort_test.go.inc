package socks

import (
	xnet "github.com/xtls/xray-core/common/net"
	"net"
	"testing"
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
