package socks

import (
	"context"
	"os"
	"sync"
	"time"

	"github.com/xtls/xray-core/transport/internet"
)

// One guard per outbound. Never replay a request or migrate a connection.
type tfoGuard struct {
	mu      sync.Mutex
	probing bool
	warm    int
	until   time.Time
}

var guardEnabled = os.Getenv("XCLI_LAB_TFO_GUARD") == "on"

func (g *tfoGuard) begin(t time.Time) bool {
	g.mu.Lock()
	defer g.mu.Unlock()
	if t.Before(g.until) || g.probing {
		return false
	}
	// Cookie acquisition and first warm exchange are separate.
	g.probing = g.warm < 2
	return true
}

func (g *tfoGuard) finish(t time.Time, elapsed time.Duration, ok bool) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if t.Before(g.until) {
		return
	}
	g.probing = false
	if !ok || elapsed >= 800*time.Millisecond {
		g.until = t.Add(5 * time.Minute)
		g.warm = 0
	} else if g.warm < 2 {
		g.warm++
	}
}

func (g *tfoGuard) prepare(ctx context.Context) (context.Context, func(bool)) {
	if !guardEnabled {
		return ctx, nil
	}
	start := time.Now()
	if !g.begin(start) {
		return internet.WithoutTrialTFO(ctx), nil
	}
	return ctx, func(ok bool) {
		end := time.Now()
		g.finish(end, end.Sub(start), ok)
	}
}
