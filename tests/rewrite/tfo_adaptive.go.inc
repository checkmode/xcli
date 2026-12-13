package socks

import (
	"context"
	"github.com/xtls/xray-core/transport/internet"
	"os"
	"sync"
	"time"
)

// Per-outbound state. Ordinary connections never block behind a probe.
type tfoGuard struct {
	mu         sync.Mutex
	generation uint64
	active     int
	warm       int
	lastOK     time.Time
	until      time.Time
	backoff    time.Duration
}

var guardEnabled = os.Getenv("XCLI_LAB_TFO_GUARD") == "adaptive"

func (g *tfoGuard) begin(t time.Time) (uint64, bool) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if t.Before(g.until) || g.active >= 2 ||
		(g.active > 0 && (g.warm < 2 || t.Sub(g.lastOK) >= 250*time.Millisecond)) {
		return 0, false
	}
	g.active++
	return g.generation, true
}

func (g *tfoGuard) finish(gen uint64, t time.Time, elapsed time.Duration, ok bool) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if gen != g.generation {
		return
	}
	g.active--
	if !ok || elapsed >= 800*time.Millisecond {
		g.generation++
		g.active = 0
		g.warm = 0
		g.backoff = min(5*time.Minute, max(30*time.Second, 2*g.backoff))
		g.until = t.Add(g.backoff)
		return
	}
	g.lastOK = t
	if g.warm < 2 {
		g.warm++
	}
	if g.warm == 2 {
		g.backoff = 0
	}
}

func (g *tfoGuard) prepare(ctx context.Context) (context.Context, func(bool)) {
	if !guardEnabled {
		return ctx, nil
	}
	start := time.Now()
	gen, ok := g.begin(start)
	if !ok {
		return internet.WithoutTrialTFO(ctx), nil
	}
	return ctx, func(ok bool) {
		end := time.Now()
		g.finish(gen, end, end.Sub(start), ok)
	}
}
