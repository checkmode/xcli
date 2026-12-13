package socks

import (
	xnet "github.com/xtls/xray-core/common/net"
	"net"
	"testing"
	"time"
)

func TestBurstExpiry(t *testing.T) {
	var h burstHistory
	for i, ms := range []int{0, 200, 500, 900, 1000, 2000, 2500, 3000, 3500, 7000, 10500} {
		h.observe(time.UnixMilli(int64(ms)))
		want := time.Second
		if i == 3 || i == 4 || i == 8 {
			want = 4 * time.Second
		}
		if h.lifetime() != want {
			t.Fatalf("TTL at %d = %s", ms, h.lifetime())
		}
	}
}

// A visibly closed spare is discarded even within the extended lifetime.
// Disable refills here to isolate checkout from any subsequent dial.
func TestBurstClosedBeforeCheckout(t *testing.T) {
	t.Chdir(t.TempDir())
	listener, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	local, err := net.DialTimeout("tcp4", listener.Addr().String(), time.Second)
	if err != nil {
		t.Fatal(err)
	}
	defer local.Close()
	peer, err := listener.Accept()
	if err != nil {
		t.Fatal(err)
	}
	peer.Close()
	deadline := time.Now().Add(time.Second)
	for idleSocket(local, false) {
		if time.Now().After(deadline) {
			t.Fatal("peer EOF not visible")
		}
		time.Sleep(time.Millisecond)
	}
	r := singleReserve{spare: local, expires: time.Now().Add(4 * time.Second), filling: true}
	if r.take(nil, xnet.Destination{}, "warm") != nil || r.spare != nil {
		t.Fatal("returned closed spare")
	}
}
