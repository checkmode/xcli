package socks

import (
	"context"
	"errors"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	xnet "github.com/xtls/xray-core/common/net"
	"github.com/xtls/xray-core/transport/internet"
	"github.com/xtls/xray-core/transport/internet/stat"
)

type heldDialer struct {
	internet.Dialer
	calls   atomic.Int32
	release chan struct{}
}

func (d *heldDialer) Dial(ctx context.Context, _ xnet.Destination) (stat.Connection, error) {
	d.calls.Add(1)
	select {
	case <-d.release:
	case <-ctx.Done():
	}
	return nil, errors.New("fixture unavailable")
}

func TestWindowBound(t *testing.T) {
	t.Chdir(t.TempDir())
	d := &heldDialer{release: make(chan struct{})}
	var r windowReserve
	var wg sync.WaitGroup
	for range 32 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if r.take(d, xnet.Destination{}, "warm") != nil {
				t.Error("unexpected hit")
			}
		}()
	}
	wg.Wait()
	close(d.release)
	for deadline := time.Now().Add(time.Second); time.Now().Before(deadline); {
		busy := false
		for i := range r.slots {
			s := &r.slots[i]
			s.mu.Lock()
			busy = busy || s.filling || s.spare != nil
			s.mu.Unlock()
		}
		if !busy {
			if n := d.calls.Load(); n != 4 {
				t.Fatalf("got %d background dials", n)
			}
			return
		}
		time.Sleep(time.Millisecond)
	}
	t.Fatal("failed fills did not release slots")
}
