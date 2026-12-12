package socks

import (
	"testing"
	"time"
)

func TestSparseRecovery(t *testing.T) {
	original := demandMode
	defer func() { demandMode = original }()
	for mode, expected := range map[string][]bool{
		"eager":    {true, true, true, true, true, true, true},
		"strict":   {false, false, false, false, true, false, true},
		"adaptive": {true, true, false, false, true, true, true},
	} {
		demandMode = mode
		var d reserveDemand
		for i, offset := range []int{0, 1500, 3000, 4500, 4750, 5750, 6800} {
			got := d.allow(time.UnixMilli(int64(offset)), i == 6)
			if got != expected[i] {
				t.Fatalf("%s at %d got %t", mode, i, got)
			}
		}
	}
}
