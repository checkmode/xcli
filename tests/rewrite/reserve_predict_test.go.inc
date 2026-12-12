package socks

import (
	"testing"
	"time"
)

func TestPredictGapClasses(t *testing.T) {
	original := demandMode
	defer func() { demandMode = original }()
	demandMode = "predict"
	var d reserveDemand
	now := time.Unix(10, 0)
	if !d.allow(now, false) {
		t.Fatal("first request")
	}
	// Learn a quiet period followed by pairs, then a sustained stream.
	for range 10 {
		now = now.Add(1500 * time.Millisecond)
		d.allow(now, false)
	}
	if d.score[0] != 0 {
		t.Fatal("sparse history")
	}
	for range 10 {
		now = now.Add(500 * time.Millisecond)
		d.allow(now, false)
		now = now.Add(1500 * time.Millisecond)
		d.allow(now, false)
	}
	if d.score != [2]uint8{3, 0} {
		t.Fatal("alternating gaps")
	}
	for range 10 {
		now = now.Add(250 * time.Millisecond)
		d.allow(now, false)
	}
	if d.score != [2]uint8{3, 3} {
		t.Fatal("sustained demand")
	}
	var another reserveDemand
	if !another.allow(now, false) || another.gaps != 0 {
		t.Fatal("unexpected shared state")
	}
}
