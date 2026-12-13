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
	var n atomic.Int64
	var wg sync.WaitGroup
	for i := 0; i < 32; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if a.begin(now) {
				n.Add(1)
			}
		}()
	}
	wg.Wait()
	if n.Load() != 1 {
		t.Fatal("parallel probes")
	}
	a.finish(now, time.Millisecond, true)
	if !a.begin(now) || a.begin(now) {
		t.Fatal("warm test")
	}
	a.finish(now, 800*time.Millisecond, true)
	if a.begin(now.Add(time.Minute)) || !b.begin(now) {
		t.Fatal("cooldown or isolation")
	}
	now = now.Add(5 * time.Minute)
	for i := 0; i < 2; i++ {
		if !a.begin(now) {
			t.Fatal("retry")
		}
		a.finish(now, time.Millisecond, true)
	}
	if !a.begin(now) || !a.begin(now) {
		t.Fatal("open")
	}
	a.finish(now, 0, false)
	a.finish(now, time.Millisecond, true)
	if a.begin(now) {
		t.Fatal("late reply")
	}
}
