package socks

import (
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func TestTrialGuard(t *testing.T) {
	var a, b tfoGuard
	now := time.Now()
	start := func() uint64 {
		v, ok := a.begin(now)
		if !ok {
			t.Fatal("unexpected bypass")
		}
		return v
	}
	bypass := func(at time.Time) {
		if _, ok := a.begin(at); ok {
			t.Fatal("unexpected probe")
		}
	}
	for i := 0; i < 2; i++ {
		gen := start()
		bypass(now)
		a.finish(gen, now, time.Millisecond, true)
	}
	var count atomic.Int64
	var wg sync.WaitGroup
	for i := 0; i < 32; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if _, ok := a.begin(now); ok {
				count.Add(1)
			}
		}()
	}
	wg.Wait()
	if count.Load() != 2 {
		t.Fatal("warm concurrency")
	}
	a.finish(0, now, 800*time.Millisecond, true)
	if _, ok := b.begin(now); !ok {
		t.Fatal("outbound isolation")
	}
	for _, seconds := range []int{30, 60, 120, 240, 300, 300} {
		now = now.Add(time.Duration(seconds) * time.Second)
		bypass(now.Add(-time.Nanosecond))
		gen := start()
		a.finish(0, now, time.Millisecond, true)
		bypass(now)
		a.finish(gen, now, time.Millisecond, false)
	}
	now = now.Add(5 * time.Minute)
	for i := 0; i < 2; i++ {
		a.finish(start(), now, time.Millisecond, true)
	}
	now = now.Add(time.Second)
	gen := start()
	bypass(now)
	a.finish(gen, now, time.Second, true)
	if a.backoff != 30*time.Second {
		t.Fatal("reset")
	}
}
