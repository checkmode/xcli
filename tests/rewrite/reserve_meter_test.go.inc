package socks

import (
	"encoding/binary"
	"os"
	"sync"
	"syscall"
	"testing"
)

func TestMappedEvents(t *testing.T) {
	t.Chdir(t.TempDir())
	previous := mappedMeter
	mappedMeter = true
	defer func() {
		mappedMeter = previous
		if meter.data != nil {
			syscall.Munmap(meter.data)
		}
		meter.data = nil
		meter.initialized = false
	}()
	var wg sync.WaitGroup
	for i, event := range []byte("HMSPFC") {
		for range 4 {
			wg.Add(1)
			go func() {
				defer wg.Done()
				for range (i + 1) * 1000 {
					markReserve(event)
				}
			}()
		}
	}
	wg.Wait()
	data, err := os.ReadFile("reserve.counts")
	if err != nil || len(data) != 48 {
		t.Fatalf("invalid snapshot: %v", err)
	}
	for i := range 6 {
		if got := binary.LittleEndian.Uint64(data[8*i:]); got != uint64(4000*(i+1)) {
			t.Fatalf("counter %d: %d", i, got)
		}
	}
	if _, err := os.Stat("reserve.events"); !os.IsNotExist(err) {
		t.Fatal("unexpected per-event log")
	}
}
